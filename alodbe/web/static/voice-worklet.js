// Mikrofon örneklerini 512'lik parçalar hâlinde ana iş parçacığına iletir.
class Capture extends AudioWorkletProcessor {
  constructor() { super(); this.buffer = new Float32Array(512); this.size = 0; }
  process(inputs) {
    const input = inputs[0][0];
    if (input) for (let i = 0; i < input.length; i += 1) {
      this.buffer[this.size] = input[i]; this.size += 1;
      if (this.size === 512) { this.port.postMessage(this.buffer.slice()); this.size = 0; }
    }
    return true;
  }
}
registerProcessor("alodbe-capture", Capture);
