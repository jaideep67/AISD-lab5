import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { getWsUrl } from './types.js';

/**
 * Reconnecting WebSocket client hook for `/ws/alerts`.
 * Handles WsEnvelope frames (`snapshot`, `alert`, `status`, `heartbeat`, `error`)
 * and emits periodic `ping` heartbeats.
 */
export function useAlertsWebSocket({ onEnvelope, enabled = true } = {}) {
  const [connectionState, setConnectionState] = useState(enabled ? 'connecting' : 'disconnected');
  const [lastEnvelope, setLastEnvelope] = useState(null);
  const [lastHeartbeatAt, setLastHeartbeatAt] = useState(null);

  const onEnvelopeRef = useRef(onEnvelope);
  onEnvelopeRef.current = onEnvelope;

  const wsRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const heartbeatTimerRef = useRef(null);
  const attemptRef = useRef(0);
  const unmountedRef = useRef(false);

  const clearTimers = useCallback(() => {
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    if (heartbeatTimerRef.current) {
      clearInterval(heartbeatTimerRef.current);
      heartbeatTimerRef.current = null;
    }
  }, []);

  const connect = useCallback(() => {
    if (!enabled || unmountedRef.current) return;

    clearTimers();
    if (
      wsRef.current &&
      (wsRef.current.readyState === WebSocket.OPEN || wsRef.current.readyState === WebSocket.CONNECTING)
    ) {
      try {
        wsRef.current.close();
      } catch {
        // ignore close errors during manual reconnect
      }
    }

    setConnectionState(attemptRef.current > 0 ? 'reconnecting' : 'connecting');

    let ws;
    try {
      ws = new WebSocket(getWsUrl('/ws/alerts'));
    } catch {
      setConnectionState('disconnected');
      return;
    }
    wsRef.current = ws;

    ws.onopen = () => {
      if (unmountedRef.current) return;
      attemptRef.current = 0;
      setConnectionState('connected');
      setLastHeartbeatAt(new Date().toISOString());

      heartbeatTimerRef.current = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          try {
            ws.send('ping');
          } catch {
            // ignore send failure; onclose handles reconnect
          }
        }
      }, 25000);
    };

    ws.onmessage = (event) => {
      if (unmountedRef.current) return;
      try {
        const envelope = JSON.parse(event.data);
        setLastEnvelope(envelope);
        if (envelope?.type === 'heartbeat' || envelope?.type === 'snapshot') {
          setLastHeartbeatAt(new Date().toISOString());
        }
        if (typeof onEnvelopeRef.current === 'function') {
          onEnvelopeRef.current(envelope);
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onerror = () => {
      // onclose triggers reconnect
    };

    ws.onclose = () => {
      if (unmountedRef.current) return;
      clearTimers();
      setConnectionState('reconnecting');
      attemptRef.current += 1;
      const delayMs = Math.min(1000 * 2 ** Math.min(attemptRef.current - 1, 3), 10000);
      reconnectTimerRef.current = setTimeout(() => {
        connect();
      }, delayMs);
    };
  }, [clearTimers, enabled]);

  useEffect(() => {
    unmountedRef.current = false;
    if (enabled) {
      connect();
    } else {
      setConnectionState('disconnected');
    }

    return () => {
      unmountedRef.current = true;
      clearTimers();
      if (wsRef.current) {
        try {
          wsRef.current.close();
        } catch {
          // ignore cleanup error
        }
        wsRef.current = null;
      }
    };
  }, [clearTimers, connect, enabled]);

  const reconnect = useCallback(() => {
    attemptRef.current = 0;
    connect();
  }, [connect]);

  return {
    connectionState,
    lastEnvelope,
    lastHeartbeatAt,
    reconnect,
  };
}

const WsContext = createContext({
  connectionState: 'disconnected',
  lastEnvelope: null,
  lastHeartbeatAt: null,
  reconnect: () => {},
  subscribe: () => () => {},
});

export function WsProvider({ children }) {
  const listenersRef = useRef(new Set());

  const handleEnvelope = useCallback((envelope) => {
    listenersRef.current.forEach((listener) => {
      try {
        listener(envelope);
      } catch {
        // isolate subscriber errors
      }
    });
  }, []);

  const ws = useAlertsWebSocket({ onEnvelope: handleEnvelope, enabled: true });

  const subscribe = useCallback((listener) => {
    listenersRef.current.add(listener);
    return () => {
      listenersRef.current.delete(listener);
    };
  }, []);

  return React.createElement(
    WsContext.Provider,
    { value: { ...ws, subscribe } },
    children,
  );
}

export function useWsContext() {
  return useContext(WsContext);
}

export function useWsSubscription(handler) {
  const { subscribe } = useWsContext();
  const handlerRef = useRef(handler);
  handlerRef.current = handler;

  useEffect(() => {
    return subscribe((envelope) => {
      if (typeof handlerRef.current === 'function') {
        handlerRef.current(envelope);
      }
    });
  }, [subscribe]);
}
