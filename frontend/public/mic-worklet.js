// Captures mic audio, resamples to 16 kHz, emits 16-bit PCM chunks (~40 ms) plus a loudness value.
class MicProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.buf = [];
    this.pos = 0;
  }
  process(inputs) {
    const ch = inputs[0][0];
    if (!ch) return true;
    let sum = 0;
    for (let i = 0; i < ch.length; i++) sum += ch[i] * ch[i];
    const rms = Math.sqrt(sum / ch.length);
    while (this.pos < ch.length) {
      this.buf.push(ch[Math.floor(this.pos)]);
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    if (this.buf.length >= 640) {
      const pcm = new Int16Array(this.buf.length);
      for (let i = 0; i < this.buf.length; i++) {
        const s = Math.max(-1, Math.min(1, this.buf[i]));
        pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }
      this.port.postMessage({ pcm: pcm.buffer, rms }, [pcm.buffer]);
      this.buf = [];
    }
    return true;
  }
}
registerProcessor("mic-processor", MicProcessor);
