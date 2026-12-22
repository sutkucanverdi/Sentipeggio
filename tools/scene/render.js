// Renders one backdrop in tiles and hands it to serve.py as a PNG.
// Open render.html?time=dawn&w=2560&samples=12 (add &save=1 to write the file).
export const TIMES = {
  dawn: { azimuth: -12, elevation: 1.6, light: [20, 19.4, 18.6], haze: 1.6, cover: 0.4, wind: [0, 0], exposure: 0.62, lift: 2.8, night: 0, windows: 0.5 },
  day: { azimuth: -112, elevation: 34, light: [20, 19.6, 19], haze: 1.2, cover: 0.42, wind: [2.3, 0.6], exposure: 0.32, lift: 1, night: 0, windows: 0 },
  dusk: { azimuth: -24, elevation: -0.8, light: [20, 18.8, 18.4], haze: 1.2, cover: 0.42, wind: [5.1, 1.7], exposure: 1.45, lift: 2.8, night: 0, windows: 1.0 },
  night: { azimuth: -27, elevation: 16, light: [0.42, 0.45, 0.50], haze: 0.7, cover: 0.34, wind: [8.4, 0.3], exposure: 2.9, lift: 2.2, night: 1, windows: 0.7 },
}
export const VIEW = [-1.0, 0, 1.0, 0.8]

const query = new URLSearchParams(location.search)
const times = (query.get('time') ?? 'dawn').split(',')
const width = Number(query.get('w') ?? 1280)
const samples = Number(query.get('samples') ?? 2)
const crop = query.get('view')?.split(',').map(Number) ?? VIEW
const height = Math.round((width * (crop[3] - crop[1])) / (crop[2] - crop[0]))

const log = document.getElementById('log')
const canvas = document.getElementById('c')
canvas.width = width
canvas.height = height
const gl = canvas.getContext('webgl2', { preserveDrawingBuffer: true, alpha: false })
gl.getExtension('EXT_color_buffer_float')
gl.getExtension('EXT_float_blend')
gl.getExtension('OES_texture_float_linear')

const VERT = `#version 300 es
void main() { vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0); }`

// Filmic curve (Hable's shape, kept soft in the highlights) and a light grade.
const FINISH = `#version 300 es
precision highp float;
uniform sampler2D uSum; uniform float uScale; uniform float uExposure;
out vec4 color;
vec3 curve(vec3 x) {
  // ACES fit in its own colour space, so bright colours turn pale instead of neon.
  const mat3 A = mat3(0.59719, 0.07600, 0.02840, 0.35458, 0.90834, 0.13383, 0.04823, 0.01566, 0.83777);
  const mat3 B = mat3(1.60475, -0.10208, -0.00327, -0.53108, 1.10813, -0.07276, -0.07367, -0.00605, 1.07602);
  x = A * x;
  x = (x * (x + 0.0245786) - 0.000090537) / (x * (0.983729 * x + 0.4329510) + 0.238081);
  return clamp(B * x, 0.0, 1.0);
}
void main() {
  vec3 c = texelFetch(uSum, ivec2(gl_FragCoord.xy), 0).rgb * uScale * uExposure;
  c = curve(c);
  c = mix(c * 12.92, 1.055 * pow(max(c, 1e-6), vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c));
  float grain = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715)))) - 0.5;
  color = vec4(c + grain / 255.0, 1.0);
}`

function program(frag) {
  const p = gl.createProgram()
  for (const [type, source] of [[gl.VERTEX_SHADER, VERT], [gl.FRAGMENT_SHADER, frag]]) {
    const s = gl.createShader(type)
    gl.shaderSource(s, source)
    gl.compileShader(s)
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s))
    gl.attachShader(p, s)
  }
  gl.linkProgram(p)
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p))
  return p
}

const halton = (i, b) => { let f = 1, r = 0; while (i > 0) { f /= b; r += f * (i % b); i = Math.floor(i / b) } return r }
const pause = () => new Promise((done) => { const c = new MessageChannel(); c.port1.onmessage = done; c.port2.postMessage(0) })

const LAND_TEXELS = 4096

function surface(w, h, filter) {
  const texture = gl.createTexture()
  gl.bindTexture(gl.TEXTURE_2D, texture)
  gl.texStorage2D(gl.TEXTURE_2D, 1, gl.RGBA32F, w, h)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, filter)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, filter)
  const target = gl.createFramebuffer()
  gl.bindFramebuffer(gl.FRAMEBUFFER, target)
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0)
  return { texture, target }
}

/** Draws in small tiles and waits for each, so the driver never sees one long job. */
async function tiles(w, h, size) {
  const pixel = new Float32Array(4)
  for (let y = 0; y < h; y += size) {
    for (let x = 0; x < w; x += size) {
      gl.scissor(x, y, size, size)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
      gl.readPixels(x, y, 1, 1, gl.RGBA, gl.FLOAT, pixel)
    }
    await pause()
  }
}

async function main() {
  const started = performance.now()
  const source = await (await fetch('backdrop.frag', { cache: 'no-store' })).text()
  const land = program(source.replace('#version 300 es', '#version 300 es\n#define LAND'))
  const scene = program(source)
  const finish = program(FINISH)
  const map = surface(LAND_TEXELS, LAND_TEXELS, gl.LINEAR)
  gl.useProgram(land)
  gl.uniform2f(gl.getUniformLocation(land, 'uRes'), LAND_TEXELS, LAND_TEXELS)
  gl.viewport(0, 0, LAND_TEXELS, LAND_TEXELS)
  gl.enable(gl.SCISSOR_TEST)
  await tiles(LAND_TEXELS, LAND_TEXELS, 512)
  const { texture, target } = surface(width, height, gl.NEAREST)
  gl.activeTexture(gl.TEXTURE1)
  gl.bindTexture(gl.TEXTURE_2D, map.texture)
  gl.activeTexture(gl.TEXTURE0)
  gl.bindTexture(gl.TEXTURE_2D, texture)
  gl.viewport(0, 0, width, height)
  for (const time of times) await render(time, scene, finish, target)
  document.title = 'done'
  log.textContent = `${times}: done in ${Math.round(performance.now() - started)} ms`
}

async function render(time, scene, finish, target) {
  const set = { ...TIMES[time] }
  for (const key of ['azimuth', 'elevation', 'haze', 'cover', 'exposure', 'lift']) if (query.has(key)) set[key] = Number(query.get(key))
  gl.bindFramebuffer(gl.FRAMEBUFFER, target)
  gl.scissor(0, 0, width, height)
  gl.clearColor(0, 0, 0, 0)
  gl.clear(gl.COLOR_BUFFER_BIT)

  const at = (name) => gl.getUniformLocation(scene, name)
  const az = (set.azimuth * Math.PI) / 180, el = (set.elevation * Math.PI) / 180
  gl.useProgram(scene)
  gl.uniform2f(at('uRes'), width, height)
  gl.uniform4f(at('uView'), ...crop)
  gl.uniform3f(at('uSunDir'), Math.sin(az) * Math.cos(el), Math.sin(el), Math.cos(az) * Math.cos(el))
  gl.uniform3f(at('uSunLight'), ...set.light)
  gl.uniform1f(at('uHaze'), set.haze)
  gl.uniform1f(at('uCover'), set.cover)
  gl.uniform1f(at('uNight'), set.night)
  gl.uniform1f(at('uWindows'), set.windows)
  gl.uniform1f(at('uLift'), set.lift)
  gl.uniform2f(at('uWind'), ...set.wind)
  gl.enable(gl.SCISSOR_TEST)
  gl.blendFunc(gl.ONE, gl.ONE)

  gl.uniform1i(at('uLand'), 1)
  for (let s = 0; s < samples; s++) {
    gl.bindFramebuffer(gl.FRAMEBUFFER, target)
    gl.useProgram(scene)
    gl.enable(gl.BLEND)
    gl.uniform2f(at('uJitter'), halton(s + 1, 2) - 0.5, halton(s + 1, 3) - 0.5)
    await tiles(width, height, 160)
    gl.bindFramebuffer(gl.FRAMEBUFFER, null)
    gl.disable(gl.BLEND)
    gl.scissor(0, 0, width, height)
    gl.useProgram(finish)
    gl.uniform1f(gl.getUniformLocation(finish, 'uScale'), 1 / (s + 1))
    gl.uniform1f(gl.getUniformLocation(finish, 'uExposure'), set.exposure)
    gl.drawArrays(gl.TRIANGLES, 0, 3)
    log.textContent = `${time}: sample ${s + 1}/${samples}`
  }
  if (query.has('save')) {
    const blob = await new Promise((done) => canvas.toBlob(done, 'image/png'))
    await fetch(`/save/${time}${query.get('save') === '1' ? '' : query.get('save')}`, { method: 'POST', body: blob })
  }
}
main().catch((error) => { log.textContent = `${error.name}: ${error.message}`; document.title = 'failed' })
