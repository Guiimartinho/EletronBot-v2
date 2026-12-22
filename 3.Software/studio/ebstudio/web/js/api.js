// The Studio's API, from the page: a WebSocket that reconnects by itself, and HTTP for the
// moves and the pictures.

export class Api extends EventTarget {
  constructor() {
    super();
    this.waiting = new Map();
    this.id = 0;
    this.wait = 500;
    this.open();
  }

  open() {
    const scheme = location.protocol === 'https:' ? 'wss' : 'ws';
    this.socket = new WebSocket(`${scheme}://${location.host}/api/ws`);
    this.socket.binaryType = 'blob';
    this.socket.onopen = () => {
      this.wait = 500;
      this.emit('online', true);
    };
    this.socket.onmessage = ({ data }) => {
      if (typeof data !== 'string') {
        this.emit('display', data);
        return;
      }
      const message = JSON.parse(data);
      if (message.type === 'done') this.settle(message);
      else this.emit(message.type, message);
    };
    this.socket.onclose = () => {
      this.emit('online', false);
      for (const { reject } of this.waiting.values()) reject(new Error('offline'));
      this.waiting.clear();
      setTimeout(() => this.open(), this.wait);
      this.wait = Math.min(this.wait * 1.6, 5000);
    };
  }

  emit(type, detail) {
    this.dispatchEvent(new CustomEvent(type, { detail }));
  }

  settle({ id, error, result }) {
    const promise = this.waiting.get(id);
    this.waiting.delete(id);
    if (promise) error ? promise.reject(new Error(error)) : promise.resolve(result);
    else if (error) this.emit('failed', error);
  }

  /** Send a command and forget it: for what is sent many times a second. */
  tell(command, args = {}) {
    if (this.socket.readyState === WebSocket.OPEN) this.socket.send(JSON.stringify({ do: command, ...args }));
  }

  /** Send a command; its result, or an Error with what is wrong. */
  ask(command, args = {}) {
    return new Promise((resolve, reject) => {
      if (this.socket.readyState !== WebSocket.OPEN) {
        reject(new Error('offline'));
        return;
      }
      const id = ++this.id;
      this.waiting.set(id, { resolve, reject });
      this.socket.send(JSON.stringify({ do: command, id, ...args }));
    });
  }

  async http(method, path, body) {
    const response = await fetch(`/api/${path}`, {
      method,
      body: body === undefined || body instanceof Blob ? body : JSON.stringify(body),
    });
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(data.error ?? response.statusText), { note: data.note });
    return data;
  }
}
