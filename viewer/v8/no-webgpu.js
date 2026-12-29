// The galaxy's library asks for three.js's second way of drawing (WebGPU, 2.3 MB) and then never uses it, as galaxy.js doesn't turn it on. This stands in its place.
export class WebGPURenderer { constructor() { throw new Error('not used here'); } }
