export function createScanWebSocket(scanId, { onMessage, onError, onClose, onOpen }) {
  const envWs = import.meta.env.VITE_WS_BASE_URL;
  let wsUrl;
  if (envWs) {
    wsUrl = `${envWs.replace(/\/$/, '')}/ws/scan/${encodeURIComponent(scanId)}`;
  } else {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    wsUrl = `${protocol}//${window.location.host}/ws/scan/${encodeURIComponent(scanId)}`;
  }

  const socket = new WebSocket(wsUrl);
  let heartbeatTimer = null;
  let disposed = false;

  socket.onopen = () => {
    if (disposed) {
      socket.close();
      return;
    }
    if (onOpen) onOpen();
    heartbeatTimer = window.setInterval(() => {
      if (socket.readyState === WebSocket.OPEN) {
        socket.send('ping');
      }
    }, 15000);
  };

  socket.onmessage = (event) => {
    if (disposed) return;
    try {
      const data = JSON.parse(event.data);
      if (data.type === 'pong') return;
      if (onMessage) onMessage(data);
    } catch {
      // ignore malformed frames
    }
  };

  socket.onerror = (err) => {
    if (disposed) return;
    if (onError) onError(err);
  };

  socket.onclose = (ev) => {
    if (heartbeatTimer) window.clearInterval(heartbeatTimer);
    if (disposed) return;
    if (onClose) onClose(ev);
  };

  return () => {
    disposed = true;
    if (heartbeatTimer) window.clearInterval(heartbeatTimer);
    if (socket.readyState === WebSocket.OPEN) {
      socket.close();
    }
  };
}
