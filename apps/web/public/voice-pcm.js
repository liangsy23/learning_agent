class StudentSpeechCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.buffer = new Int16Array(2048);
    this.used = 0;
    this.finished = false;
    this.port.onmessage = () => {
      this.finished = true;
      if (this.used) this.port.postMessage(this.buffer.slice(0, this.used).buffer);
      this.port.postMessage('finished');
    };
  }
  process(inputs) {
    if (this.finished) return false;
    for (const sample of inputs[0]?.[0] || []) {
      this.buffer[this.used++] = Math.round(Math.max(-1, Math.min(1, sample)) * 32767);
      if (this.used === this.buffer.length) {
        this.port.postMessage(this.buffer.buffer, [this.buffer.buffer]);
        this.buffer = new Int16Array(2048);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor('student-speech', StudentSpeechCapture);
