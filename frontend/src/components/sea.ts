import type { SceneTime } from '../lib/scene'

/*
 * The sea, drawn live below the horizon. A pixel looks down at a sum of travelling waves;
 * what it shows is the picture of the sky and the island mirrored in the wave it meets,
 * the light coming up from the water, and the path of the sun or the moon.
 *
 * Waves too small for a pixel are not drawn but counted as roughness, which spreads the
 * reflection. Without that the far sea would shimmer.
 */
const VERTEX = `#version 300 es
void main() {
  vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
  gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}`

const FRAGMENT = `#version 300 es
precision highp float;
uniform vec2 uSize;       // canvas pixels
uniform float uScale;     // view units per canvas pixel
uniform float uCentre;
uniform float uTime;
uniform sampler2D uSky;
uniform vec3 uSun;        // towards the light that lays the path
uniform vec3 uSunColor;
uniform vec3 uDeep;
uniform vec2 uLamp;
uniform float uLampOn;
out vec4 color;

const float EYE = 5.0;
const float G = 9.81;
const float PI = 3.14159265;
const int WAVES = 18;

vec3 sky(vec2 at, float blur) {
  // Past its sides the picture is mirrored; over its top it stays as it is.
  vec2 uv = vec2(at.x * 0.5 + 0.5, 1.0 - clamp(at.y / 0.8, 0.004, 0.996));
  vec3 c = textureLod(uSky, uv, blur).rgb;
  return c * c;
}

float hash(vec2 p) {
  p = fract(p * vec2(123.34, 456.21));
  p += dot(p, p + 45.32);
  return fract(p.x * p.y);
}
float noise(vec2 p) {
  vec2 i = floor(p), f = fract(p);
  f = f * f * (3.0 - 2.0 * f);
  return mix(mix(hash(i), hash(i + vec2(1, 0)), f.x), mix(hash(i + vec2(0, 1)), hash(i + vec2(1, 1)), f.x), f.y);
}

// Height and slope of the water at p. foot: how much water one pixel covers, across and
// along the view. lost: the slopes that were too fine to draw.
vec3 water(vec2 p, vec2 foot, int count, out float lost) {
  float angle = 0.6, len = 23.0, steep = 0.061;
  vec3 sum = vec3(0.0);
  lost = 0.0;
  for (int i = 0; i < count; i++) {
    float spread = 0.55 + 0.05 * float(i);
    vec2 dir = vec2(sin(angle * spread + 0.45), -cos(angle * spread + 0.45));
    float k = 2.0 * PI / len;
    float seen = 1.0 - smoothstep(0.12, 0.45, dot(abs(dir), foot) / len);
    float phase = dot(dir, p) * k + sqrt(G * k) * uTime * 0.85 + float(i) * 1.7;
    // Pointed crests and flat troughs.
    float crest = exp(1.35 * (sin(phase) - 1.0));
    float a = steep / k;
    sum.x += a * seen * (crest * 2.0 - 0.75);
    sum.yz += dir * steep * seen * 2.7 * crest * cos(phase);
    lost += (1.0 - seen * seen) * steep * steep * 0.55;
    // Each wave bends the ground under the next, so the pattern never looks woven.
    p += dir * crest * a * 0.55;
    len *= 0.735;
    steep *= 0.975;
    angle += 2.39996;
    angle = mod(angle + PI, 2.0 * PI) - PI;
  }
  return sum;
}

void main() {
  vec2 pixel = gl_FragCoord.xy;
  float x = (pixel.x - 0.5 * uSize.x) * uScale + uCentre;
  float y = -max((uSize.y - pixel.y) * uScale, 1e-4);
  vec3 ray = vec3(x, y, 1.0);

  // Meet the surface: a few steps towards where the ray and the wave agree. Far away the
  // waves are lower than a pixel, so the flat sea will do.
  float z = EYE / -y, lost;
  vec2 foot = vec2(z * uScale, z * z * uScale / EYE);
  if (z < 160.0) {
    float near = 1.0 - smoothstep(110.0, 160.0, z);
    for (int i = 0; i < 3; i++) {
      float h = water(vec2(x * z, z), foot, 7, lost).x * near;
      z = mix(z, clamp((EYE - h) / -y, 2.0, 200.0), 0.62);
    }
    foot = vec2(z * uScale, z * z * uScale / EYE);
  }
  vec2 p = vec2(x * z, z);
  vec3 w = water(p, foot, WAVES, lost);
  vec3 n = normalize(vec3(-w.y, 1.0, -w.z));
  vec3 view = -normalize(ray);
  float rough = sqrt(lost + 0.0016);

  // Seen at a slant, the sides of the waves that face us are the ones that count.
  float facing = max(dot(n, view), 0.02);
  float fresnel = 0.02 + 0.98 * pow(1.0 - facing, 5.0 * exp(-2.69 * rough)) / (1.0 + 22.7 * pow(rough, 1.5));

  vec3 r = reflect(-view, n);
  r.y = abs(r.y) + 0.002;
  vec2 at = r.xy / max(r.z, 0.25);
  float blur = clamp(log2(rough * 260.0), 0.0, 7.0);
  vec3 mirror = sky(at + vec2(0.0, rough * 0.15), blur) * 0.34
              + sky(at + vec2(0.0, rough * 0.7), blur) * 0.30
              + sky(at + vec2(0.0, rough * 1.4), blur + 0.5) * 0.22
              + sky(at + vec2(0.0, rough * 2.4), blur + 1.0) * 0.14;

  // Light that went in and came out again, strongest through a thin crest.
  vec3 above = sky(vec2(x * 0.3, 0.6), 7.0);
  vec3 body = uDeep * (0.35 + 1.4 * above) * (1.0 + 1.1 * smoothstep(0.0, 1.4, w.x));
  vec3 c = mix(body, mirror, clamp(fresnel, 0.0, 1.0));

  // The path of the sun or moon: how many tiny facets point just the right way.
  vec3 half_ = normalize(uSun + view);
  vec2 need = half_.xz / max(half_.y, 0.05) - vec2(-w.y, -w.z);
  float s2 = lost + 0.0055;
  float facets = exp(-dot(need, need) / (2.0 * s2)) / (2.0 * PI * s2);
  float glint = 0.02 + 0.98 * pow(1.0 - max(dot(view, half_), 0.0), 5.0);
  c += uSunColor * min(facets, 40.0) * glint * 0.021 / max(view.y, 0.05);

  // The lighthouse in the water.
  vec2 off = at - uLamp;
  float sx = 0.004 + rough * 0.06, sy = 0.02 + rough * 0.9;
  c += vec3(1.0, 0.80, 0.50) * uLampOn * 0.55 * exp(-0.5 * (off.x * off.x / (sx * sx) + off.y * off.y / (sy * sy)));

  // White water around the rocks and along the shore.
  float swash = 0.5 + 0.5 * sin(uTime * 0.7 + x * 60.0);
  float rocks = smoothstep(0.186, 0.215, x) * smoothstep(0.415, 0.395, x) * smoothstep(640.0 + 60.0 * swash, 860.0, z);
  float shore = smoothstep(0.385, 0.42, x) * smoothstep(0.985, 0.93, x) * smoothstep(1300.0, 1900.0, z);
  float foam = clamp(rocks * (0.25 + 0.5 * noise(vec2(x * 420.0, uTime * 0.5))) + shore * 0.22 * noise(vec2(x * 300.0, uTime * 0.3)), 0.0, 1.0);
  c = mix(c, (above * 0.9 + sky(vec2(x, 0.05), 5.0) * 0.7) * 0.8, foam);

  // The last of the water dissolves in the air above the horizon.
  float air = 1.0 - exp(-z / 7000.0);
  c = mix(c, sky(vec2(x, 0.006), 3.0), air * 0.75);

  c = sqrt(max(c, 0.0));
  c += (fract(52.9829189 * fract(dot(pixel, vec2(0.06711056, 0.00583715)))) - 0.5) / 255.0;
  color = vec4(c, 1.0);
}`

type Light = { sun: [number, number]; sunColor: [number, number, number]; deep: [number, number, number]; lamp: number }

/** Where the light stands (x and y as in the picture), its colour, the water's, the lamp's power. */
export const LIGHTS: Record<SceneTime, Light> = {
  dawn: { sun: [-0.2126, 0.055], sunColor: [1.0, 0.62, 0.3], deep: [0.03, 0.055, 0.075], lamp: 0.8 },
  day: { sun: [-0.75, 1.6], sunColor: [0.9, 0.92, 0.9], deep: [0.03, 0.14, 0.19], lamp: 0.4 },
  dusk: { sun: [-0.445, 0.05], sunColor: [0.75, 0.32, 0.17], deep: [0.035, 0.045, 0.08], lamp: 0.9 },
  night: { sun: [-0.5095, 0.3218], sunColor: [0.55, 0.56, 0.55], deep: [0.012, 0.024, 0.045], lamp: 1 },
}

export type Sea = {
  draw(view: { width: number; height: number; scale: number; centre: number; seconds: number; lamp: number }): void
  /** Waits for the graphics card, so that the time a frame takes can be measured. */
  finish(): void
  dispose(): void
}

/** null when this browser or graphics card cannot draw it; the still picture then stays. */
export function createSea(canvas: HTMLCanvasElement, picture: ImageBitmap, time: SceneTime): Sea | null {
  const gl = canvas.getContext('webgl2', {
    alpha: false,
    antialias: false,
    depth: false,
    powerPreference: 'low-power',
    // Without a graphics card the processor would have to draw it. The still does better.
    failIfMajorPerformanceCaveat: true,
  })
  if (!gl) return null

  const program = gl.createProgram()
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]] as const) {
    const shader = gl.createShader(type)
    if (!shader) return null
    gl.shaderSource(shader, source)
    gl.compileShader(shader)
    gl.attachShader(program, shader)
  }
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) {
    if (import.meta.env.DEV) for (const shader of gl.getAttachedShaders(program) ?? []) console.error(gl.getShaderInfoLog(shader))
    return null
  }

  const texture = gl.createTexture()
  gl.bindTexture(gl.TEXTURE_2D, texture)
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, gl.RGBA, gl.UNSIGNED_BYTE, picture)
  gl.generateMipmap(gl.TEXTURE_2D)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.MIRRORED_REPEAT)
  gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE)

  gl.useProgram(program)
  const at = (name: string) => gl.getUniformLocation(program, name)
  const light = LIGHTS[time]
  const [sx, sy] = light.sun
  const length = Math.hypot(sx, sy, 1)
  gl.uniform3f(at('uSun'), sx / length, sy / length, 1 / length)
  gl.uniform3f(at('uSunColor'), ...light.sunColor)
  gl.uniform3f(at('uDeep'), ...light.deep)
  gl.uniform2f(at('uLamp'), 0.2622, 0.085)
  const where = {
    size: at('uSize'), scale: at('uScale'), centre: at('uCentre'), time: at('uTime'), lamp: at('uLampOn'),
  }
  const pixel = new Uint8Array(4)

  return {
    draw({ width, height, scale, centre, seconds, lamp }) {
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width
        canvas.height = height
      }
      gl.viewport(0, 0, width, height)
      gl.uniform2f(where.size, width, height)
      gl.uniform1f(where.scale, scale)
      gl.uniform1f(where.centre, centre)
      gl.uniform1f(where.time, seconds)
      gl.uniform1f(where.lamp, lamp * light.lamp)
      gl.drawArrays(gl.TRIANGLES, 0, 3)
    },
    finish() {
      gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel)
    },
    dispose() {
      gl.deleteTexture(texture)
      gl.deleteProgram(program)
    },
  }
}
