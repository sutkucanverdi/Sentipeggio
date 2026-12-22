#version 300 es
// One frame of the login scenery: sky, clouds, an island with a lighthouse, far islands.
// Rendered once per time of day by render.html and shipped as an image. The sea is not
// here: the app draws it live (frontend/src/components/Ocean.tsx).
//
// Units are metres unless a name says km. The camera stands at the origin, looks along +z.
precision highp float;
precision highp int;

// render.js compiles this file twice: with LAND it draws a map of the island's heights,
// without it the picture, which reads that map.
uniform vec2 uRes;
uniform vec2 uJitter;
uniform vec4 uView;      // left, bottom, right, top of the picture, as x/z and y/z
uniform vec3 uSunDir;
uniform vec3 uSunLight;  // irradiance above the atmosphere
uniform float uHaze;
uniform float uCover;    // how much of the sky the clouds take
uniform float uNight;    // 1 when the light is the moon
uniform vec2 uWind;      // shifts the clouds, so each time of day has its own sky
uniform float uLift;     // how much the land is lifted against the sky
uniform float uWindows;  // lit windows in the keeper's house
uniform highp sampler2D uLand;
out vec4 color;

// The square of ground the map covers.
const vec2 MAP_AT = vec2(60.0, 740.0);
const float MAP_SIZE = 2400.0;

const float PI = 3.14159265;
const float EYE = 5.0;

// ---------------------------------------------------------------- noise

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
float hash1(ivec2 p) { return float(pcg(uint(p.x) + pcg(uint(p.y)))) / 4294967295.0; }
float hash1(ivec3 p) { return float(pcg(uint(p.x) + pcg(uint(p.y) + pcg(uint(p.z))))) / 4294967295.0; }
vec2 hash2(ivec2 p) {
  uint a = pcg(uint(p.x) + pcg(uint(p.y)));
  return vec2(float(a), float(pcg(a))) / 4294967295.0;
}

// Value noise with its derivative: x is the value (-1..1), yz the slope.
vec3 noised(vec2 p) {
  vec2 f = fract(p);
  ivec2 i = ivec2(floor(p));
  vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  vec2 du = 30.0 * f * f * (f * (f - 2.0) + 1.0);
  float a = hash1(i), b = hash1(i + ivec2(1, 0)), c = hash1(i + ivec2(0, 1)), d = hash1(i + ivec2(1, 1));
  float k = a - b - c + d;
  return vec3(-1.0 + 2.0 * (a + (b - a) * u.x + (c - a) * u.y + k * u.x * u.y),
              2.0 * du * vec2(b - a + k * u.y, c - a + k * u.x));
}
float noise(vec2 p) { return noised(p).x; }

float noise3(vec3 p) {
  vec3 f = fract(p);
  ivec3 i = ivec3(floor(p));
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float n = mix(
    mix(mix(hash1(i), hash1(i + ivec3(1, 0, 0)), u.x),
        mix(hash1(i + ivec3(0, 1, 0)), hash1(i + ivec3(1, 1, 0)), u.x), u.y),
    mix(mix(hash1(i + ivec3(0, 0, 1)), hash1(i + ivec3(1, 0, 1)), u.x),
        mix(hash1(i + ivec3(0, 1, 1)), hash1(i + ivec3(1, 1, 1)), u.x), u.y), u.z);
  return n;
}

const mat2 TURN = mat2(0.8, -0.6, 0.6, 0.8);

float fbm(vec2 p, int octaves) {
  float a = 0.5, s = 0.0;
  for (int i = 0; i < octaves; i++) { s += a * noise(p); a *= 0.5; p = TURN * p * 2.03; }
  return s;
}
float fbm3(vec3 p, int octaves) {
  float a = 0.5, s = 0.0;
  for (int i = 0; i < octaves; i++) {
    s += a * noise3(p); a *= 0.5;
    p = vec3(TURN * p.xz * 2.02, p.y * 2.02 + 7.3).xzy;
  }
  return s;
}

// ---------------------------------------------------------------- air (km)

const float GROUND = 6360.0, SKY_TOP = 6460.0;
const vec3 RAY = vec3(5.802, 13.558, 33.1) * 1e-3;
const vec3 OZONE = vec3(0.650, 1.881, 0.085) * 1e-3;
const float MIE = 3.996e-3;

vec2 ball(vec3 ro, vec3 rd, float r) {
  float b = dot(ro, rd), c = dot(ro, ro) - r * r, d = b * b - c;
  if (d < 0.0) return vec2(1e9, -1e9);
  d = sqrt(d);
  return vec2(-b - d, -b + d);
}
// Densities of air molecules, haze and ozone at a height.
vec3 density(float h) {
  return vec3(exp(-h / 8.0), uHaze * exp(-h / 1.2), max(0.0, 1.0 - abs(h - 25.0) / 15.0));
}
vec3 extinction(vec3 d) { return RAY * d.x + MIE * 1.11 * d.y + OZONE * d.z; }

vec3 lightThrough(vec3 p) {
  if (ball(p, uSunDir, GROUND - 0.5).x > 0.0 && ball(p, uSunDir, GROUND - 0.5).x < 1e8) return vec3(0.0);
  float far = ball(p, uSunDir, SKY_TOP).y, dt = far / 12.0;
  vec3 depth = vec3(0.0);
  for (int i = 0; i < 12; i++) depth += density(length(p + uSunDir * (float(i) + 0.5) * dt) - GROUND) * dt;
  return exp(-extinction(depth));
}

vec3 air(vec3 rd, float farKm, out vec3 through) {
  vec3 ro = vec3(0.0, GROUND + EYE * 1e-3, 0.0);
  float far = min(farKm, ball(ro, rd, SKY_TOP).y);
  float mu = dot(rd, uSunDir);
  float phaseR = 3.0 / (16.0 * PI) * (1.0 + mu * mu);
  float g = 0.78;
  float phaseM = 3.0 / (8.0 * PI) * (1.0 - g * g) * (1.0 + mu * mu) / ((2.0 + g * g) * pow(1.0 + g * g - 2.0 * g * mu, 1.5));
  vec3 sum = vec3(0.0), depth = vec3(0.0);
  float last = 0.0;
  const int STEPS = 40;
  for (int i = 0; i < STEPS; i++) {
    // Shorter steps near the eye, where the air is thickest.
    float e = (float(i) + 1.0) / float(STEPS);
    float t = far * e * e, dt = t - last;
    vec3 p = ro + rd * (last + 0.5 * dt);
    last = t;
    float h = length(p) - GROUND;
    vec3 d = density(h) ;
    vec3 half_ = extinction(d) * dt * 0.5;
    depth += half_;
    vec3 sun = lightThrough(p);
    vec3 up = normalize(p);
    // Light scattered more than once, as a soft fill that outlives the direct light.
    vec3 fill = lightThrough(p + up * 14.0) * 0.055;
    sum += exp(-depth) * dt * (sun * (RAY * d.x * phaseR + MIE * d.y * phaseM) + fill * (RAY * d.x + MIE * d.y));
    depth += half_;
  }
  through = exp(-depth);
  return sum * uSunLight;
}

// ---------------------------------------------------------------- clouds

const float CLOUD_LOW = 1500.0, CLOUD_HIGH = 2900.0;

float cloudDensity(vec3 p, float h, bool fine) {
  float level = (h - CLOUD_LOW) / (CLOUD_HIGH - CLOUD_LOW);
  if (level < 0.0 || level > 1.0) return 0.0;
  vec2 q = p.xz * vec2(0.62, 1.0) / 5200.0 + vec2(3.7, 1.9) + uWind;
  float map = 0.5 + 0.62 * fbm(q, 4);
  // The sky overhead stays open; the clouds gather towards the horizon.
  map -= 0.55 * smoothstep(12500.0, 4500.0, length(p.xz));
  float shape = smoothstep(0.0, 0.10, level) * smoothstep(1.0, 0.25, level);
  float d = map * shape - (1.0 - uCover);
  if (d <= -0.28) return 0.0;
  vec3 w = p / 620.0;
  float n = fbm3(w, fine ? 6 : 3);
  d += (n - 0.5) * 0.95;
  return clamp(d * 3.0, 0.0, 1.0) * 0.022;
}

float hg(float mu, float g) { return (1.0 - g * g) / (4.0 * PI * pow(1.0 + g * g - 2.0 * g * mu, 1.5)); }

vec4 clouds(vec3 rd, float seed, vec3 skyUp, out float meanKm) {
  meanKm = 0.0;
  vec3 ro = vec3(0.0, GROUND * 1000.0 + EYE, 0.0);
  float a = ball(ro, rd, GROUND * 1000.0 + CLOUD_LOW).y;
  float b = ball(ro, rd, GROUND * 1000.0 + CLOUD_HIGH).y;
  if (rd.y < 0.0 || a > 95000.0) return vec4(0.0, 0.0, 0.0, 1.0);
  b = min(b, a + 16000.0);
  const int STEPS = 120;
  float dt = (b - a) / float(STEPS), t = a + dt * seed;
  float mu = dot(rd, uSunDir), T = 1.0, weight = 0.0;
  vec3 sum = vec3(0.0);
  vec3 sunHere = lightThrough(vec3(0.0, GROUND + 2.2, 0.0) + rd * a * 1e-3) * uSunLight;
  for (int i = 0; i < STEPS && T > 0.01; i++, t += dt) {
    vec3 p = ro + rd * t;
    float h = length(p) - GROUND * 1000.0;
    vec3 q = vec3(p.x, h, p.z);
    float d = cloudDensity(q, h, true);
    if (d <= 0.0) continue;
    float toSun = 0.0, step_ = 40.0;
    vec3 s = q;
    for (int j = 0; j < 7; j++) {
      s += uSunDir * step_;
      toSun += cloudDensity(s, s.y, j < 3) * step_;
      step_ *= 1.7;
    }
    // Three bounces of light, each softer and further reaching than the last.
    float lit = 0.0, ka = 1.0, kb = 1.0, kg = 1.0;
    for (int k = 0; k < 3; k++) {
      lit += kb * exp(-toSun * ka) * mix(hg(mu, 0.82 * kg), hg(mu, -0.25 * kg), 0.35);
      ka *= 0.35; kb *= 0.55; kg *= 0.5;
    }
    float level = clamp((h - CLOUD_LOW) / (CLOUD_HIGH - CLOUD_LOW), 0.0, 1.0);
    vec3 fill = skyUp * mix(0.28, 0.75, level);
    float absorb = exp(-d * dt);
    sum += T * (1.0 - absorb) * (sunHere * lit * 1.35 + fill);
    weight += T * (1.0 - absorb);
    meanKm += T * (1.0 - absorb) * t * 1e-3;
    T *= absorb;
  }
  meanKm /= max(weight, 1e-4);
  return vec4(sum, T);
}

// Thin ice clouds far above, combed out by the wind.
float cirrus(vec3 rd) {
  if (rd.y < 0.01) return 0.0;
  vec3 ro = vec3(0.0, GROUND * 1000.0, 0.0);
  float t = ball(ro, rd, GROUND * 1000.0 + 8500.0).y;
  vec2 p = rd.xz * t / 21000.0;
  p = mat2(0.93, 0.37, -0.37, 0.93) * p + uWind * 1.7;
  vec2 warp = vec2(fbm(p * 1.3 + 4.0, 4), fbm(p * 1.3 + 9.0, 4));
  float streak = fbm(vec2(p.x * 0.9, p.y * 5.0) + warp * 0.8, 7);
  float patch_ = smoothstep(-0.12, 0.55, fbm(p * 0.8 + 17.0, 4));
  return smoothstep(-0.05, 0.75, streak) * patch_ * smoothstep(0.02, 0.16, rd.y);
}

// ---------------------------------------------------------------- land

const vec2 LIGHTHOUSE = vec2(236.0, 900.0);

// Tree crowns: rounded bumps of uneven size. x: height, y: a random number per tree.
vec2 crowns(vec2 p, float cell) {
  vec2 q = p / cell;
  ivec2 i = ivec2(floor(q));
  vec2 f = fract(q);
  vec2 best = vec2(0.0);
  for (int y = -1; y <= 1; y++) for (int x = -1; x <= 1; x++) {
    ivec2 c = i + ivec2(x, y);
    vec2 r = hash2(c);
    float size = 0.55 + 0.45 * r.x;
    float d = length(vec2(x, y) + 0.15 + 0.7 * r - f) / (0.85 * size);
    float h = size * sqrt(max(0.0, 1.0 - d * d));
    if (h > best.x) best = vec2(h, fract(r.y * 17.0 + r.x * 5.0));
  }
  return best;
}

#ifdef LAND
float cone(vec2 p, vec2 c, vec2 r, float k) { return exp(-pow(length((p - c) / r), k) * 1.7); }

// The land without its fine detail. detail: number of erosion octaves.
float terrain(vec2 p, int octaves) {
  vec2 w = p + 46.0 * vec2(fbm(p / 260.0 + 1.7, 3), fbm(p / 260.0 + 8.2, 3));
  float body = 0.0;
  // The main island hangs from one long crest with two summits.
  const vec3 crest[8] = vec3[8](
    vec3(760.0, 1860.0, 62.0), vec3(905.0, 1990.0, 128.0), vec3(1060.0, 2110.0, 262.0), vec3(1215.0, 2190.0, 452.0),
    vec3(1390.0, 2290.0, 318.0), vec3(1590.0, 2370.0, 372.0), vec3(1830.0, 2440.0, 190.0), vec3(2130.0, 2480.0, 50.0));
  vec2 v = w + 60.0 * vec2(noise(p / 170.0 + 5.0), noise(p / 170.0 + 11.0));
  for (int i = 0; i < 7; i++) {
    vec2 a = crest[i].xy, along = crest[i + 1].xy - a;
    float k = clamp(dot(v - a, along) / dot(along, along), 0.0, 1.0);
    float high = mix(crest[i].z, crest[i + 1].z, k);
    float away = length(v - a - along * k) / (95.0 + 0.46 * high);
    body = max(body, high * exp(-pow(away, 1.25) * 1.15));
  }
  // The lighthouse has a rock of its own, with a broken tail towards the island.
  body = max(body, 72.0 * cone(w, LIGHTHOUSE + vec2(20.0, 14.0), vec2(92.0, 105.0), 2.0));
  body = max(body, 50.0 * cone(w, LIGHTHOUSE + vec2(124.0, 60.0), vec2(50.0, 60.0), 1.7));

  // Ridges and gullies: octaves fade where the slope already runs, as water carves it.
  vec2 q = p / 330.0, slope = vec2(0.0);
  float amp = 0.5, sum = 0.0;
  for (int i = 0; i < octaves; i++) {
    vec3 n = noised(q);
    float ridge = 1.0 - abs(n.x);
    slope += -sign(n.x) * n.yz * amp;
    sum += amp * ridge * ridge / (1.0 + 0.55 * dot(slope, slope));
    amp *= 0.47;
    q = TURN * q * 2.07;
  }
  float carve = smoothstep(10.0, 240.0, body);
  float h = body * mix(1.0, 0.46 + 1.02 * sum, 0.35 + 0.65 * carve) - 26.0;
  h += 7.0 * fbm(p / 41.0, min(octaves, 6)) * smoothstep(-8.0, 20.0, h);
  // The outer rocks are bare and broken by the sea.
  float outer = smoothstep(330.0, 230.0, length(p - LIGHTHOUSE - vec2(60.0, 30.0)));
  h += outer * (15.0 * (0.62 - abs(noise(p / 24.0))) + 7.0 * (0.6 - abs(noise(p / 10.0 + 4.0)))) * smoothstep(-14.0, 6.0, h);

  // The keeper's plateau.
  float flat_ = smoothstep(44.0, 20.0, length(p - LIGHTHOUSE - vec2(6.0, 0.0)));
  h = mix(h, 24.0, flat_);
  // Sea cliffs rise straight out of the water.
  return h > 0.0 ? h + 15.0 * smoothstep(0.0, 7.0, h) : h;
}

float woods(vec2 p, float h, float steep) {
  float w = smoothstep(17.0, 34.0, h) * smoothstep(1.75, 1.05, steep);
  w *= smoothstep(-0.55, -0.1, fbm(p / 95.0 + 31.0, 4) + 0.12);
  return w * smoothstep(30.0, 62.0, length(p - LIGHTHOUSE));
}

float steepness(vec2 p) {
  const float e = 7.0;
  float a = terrain(p + vec2(e, 0.0), 5) - terrain(p - vec2(e, 0.0), 5);
  float b = terrain(p + vec2(0.0, e), 5) - terrain(p - vec2(0.0, e), 5);
  return length(vec2(a, b)) / (2.0 * e);
}

// x: height with trees and broken rock, y: bare height, z: height without detail.
// w holds two numbers: the steepness in 1/32 steps before the point, the woods after it.
void main() {
  vec2 p = MAP_AT + gl_FragCoord.xy / uRes * MAP_SIZE;
  float h = terrain(p, 9);
  float steep = steepness(p);
  float w = woods(p, h, steep);
  float trees = crowns(p, 9.0).x * 8.5 + crowns(p + 40.0, 4.3).x * 2.6;
  float rock = 2.6 * (1.0 - abs(noise(p / 9.0))) + 1.3 * (1.0 - abs(noise(p / 3.4))) - 2.4;
  float top = h + trees * w + rock * (1.0 - w) * smoothstep(-4.0, 6.0, h) * smoothstep(20.0, 40.0, length(p - LIGHTHOUSE));
  color = vec4(top, h, terrain(p, 4), floor(min(steep, 7.9) * 32.0) + 0.98 * w);
}
#else

vec4 landAt(vec2 p) {
  vec2 q = (p - MAP_AT) / MAP_SIZE;
  if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) return vec4(-30.0);
  return textureLod(uLand, q, 0.0);
}
float surface(vec2 p) { return landAt(p).x; }
float terrain(vec2 p) { return landAt(p).y; }

vec3 surfaceNormal(vec2 p, float e) {
  return normalize(vec3(surface(p - vec2(e, 0.0)) - surface(p + vec2(e, 0.0)), 2.0 * e,
                        surface(p - vec2(0.0, e)) - surface(p + vec2(0.0, e))));
}

float landHit(vec3 ro, vec3 rd) {
  float t = 740.0 / rd.z, end = 3100.0 / rd.z, last = t;
  if (rd.x / rd.z < 0.10) return -1.0;
  for (int i = 0; i < 900 && t < end; i++) {
    vec3 p = ro + rd * t;
    if (p.y > 640.0) return -1.0;
    float gap = p.y - surface(p.xz);
    if (gap < 0.0) {
      float a = last, b = t;
      for (int j = 0; j < 9; j++) {
        float m = 0.5 * (a + b);
        vec3 q = ro + rd * m;
        if (q.y < surface(q.xz)) b = m; else a = m;
      }
      return b;
    }
    last = t;
    t += clamp(gap * 0.32, 0.7, 26.0);
  }
  return -1.0;
}

float landShadow(vec3 p, float seed) {
  float t = 5.0 + 5.0 * seed, res = 1.0;
  for (int i = 0; i < 110 && t < 1500.0; i++) {
    vec3 q = p + uSunDir * t;
    if (q.y > 640.0) break;
    float gap = q.y - terrain(q.xz) - (t < 60.0 ? 0.0 : 3.0);
    res = min(res, 0.5 + 0.5 * gap / (0.012 * t + 0.6));
    if (res <= 0.0) return 0.0;
    t += clamp(gap * 0.5, 3.0, 50.0);
  }
  return smoothstep(0.0, 1.0, res);
}

// ---------------------------------------------------------------- lighthouse

float sdBox(vec3 p, vec3 b) { vec3 q = abs(p) - b; return length(max(q, 0.0)) + min(max(q.x, max(q.y, q.z)), 0.0); }
float sdTube(vec3 p, float r, float lo, float hi) {
  vec2 d = vec2(length(p.xz) - r, abs(p.y - 0.5 * (lo + hi)) - 0.5 * (hi - lo));
  return min(max(d.x, d.y), 0.0) + length(max(d, 0.0));
}
const vec3 TOWER = vec3(236.0, 38.0, 900.0);
const float GROWN = 1.45;  // Drawn larger than life: it has to read at a glance.

// x: distance, y: material (1 white, 2 dark band, 3 metal, 4 glass, 5 roof, 6 window)
vec2 tower(vec3 p) {
  vec3 q = (p - TOWER) / GROWN;
  float r = mix(4.6, 2.9, clamp(q.y / 27.0, 0.0, 1.0));
  vec2 best = vec2(sdTube(q, r, -6.0, 27.0) * 0.9, (q.y > 9.5 && q.y < 17.5) ? 2.0 : 1.0);
  float d = sdTube(q, 4.3, 27.0, 27.9); if (d < best.x) best = vec2(d, 3.0);
  d = max(abs(sdTube(q, 4.2, 27.0, 29.4)) - 0.06, -(sin(atan(q.z, q.x) * 14.0) * 0.4 + 0.1)); if (d < best.x) best = vec2(d * 0.6, 3.0);
  d = sdTube(q, 2.15, 27.0, 31.6); if (d < best.x) best = vec2(d, 4.0);
  float roof = max(length(q.xz) - max(0.0, (35.2 - q.y) * 0.72), max(31.6 - q.y, q.y - 35.2)) * 0.7;
  if (roof < best.x) best = vec2(roof, 5.0);
  d = sdTube(q, 0.18, 35.0, 38.0); if (d < best.x) best = vec2(d, 3.0);
  // The keeper's house and its shed.
  vec3 h = q - vec3(17.0, 1.0, 1.0);
  d = sdBox(h - vec3(0.0, 1.0, 0.0), vec3(7.5, 4.0, 4.5));
  if (d < best.x) best = vec2(d, (h.z < -4.3 && abs(h.y - 1.8) < 0.9 && abs(abs(h.x) - 3.4) < 0.75) ? 6.0 : 1.0);
  float pitched = max(max(abs(h.x) - 8.1, dot(vec2(abs(h.z), h.y - 5.0), normalize(vec2(0.62, 1.0))) - 2.6), 4.8 - h.y);
  if (pitched < best.x) best = vec2(pitched, 5.0);
  return vec2(best.x * GROWN, best.y);
}
vec3 towerNormal(vec3 p) {
  vec2 e = vec2(0.03, 0.0);
  float d = tower(p).x;
  return normalize(vec3(tower(p + e.xyy).x, tower(p + e.yxy).x, tower(p + e.yyx).x) - d);
}
float towerHit(vec3 ro, vec3 rd, out float kind) {
  float t = 845.0 / rd.z;
  kind = 0.0;
  for (int i = 0; i < 150; i++) {
    vec2 d = tower(ro + rd * t);
    if (d.x < 0.02) { kind = d.y; return t; }
    t += d.x;
    if (t * rd.z > 960.0) break;
  }
  return -1.0;
}

// ---------------------------------------------------------------- far islands

float farRidge(float x, float seed, float centre, float width, float height) {
  float d = (x - centre) / width;
  float env = exp(-pow(abs(d), 1.7) * 1.5);
  float r = 0.0, a = 0.5, f = 11.0;
  for (int i = 0; i < 8; i++) { r += a * (1.0 - abs(noise(vec2(x * f, seed + float(i) * 7.1)))); a *= 0.5; f *= 2.1; }
  return height * (env * (0.35 + 0.8 * r) - 0.16);
}

// ---------------------------------------------------------------- night sky

vec3 stars(vec3 rd) {
  vec3 sum = vec3(0.0);
  vec2 p = vec2(atan(rd.x, rd.z), asin(rd.y));
  for (int k = 0; k < 3; k++) {
    float scale = k == 0 ? 60.0 : k == 1 ? 130.0 : 260.0;
    vec2 q = p * scale;
    ivec2 i = ivec2(floor(q));
    vec2 r = hash2(i + k * 911);
    float m = hash1(i + k * 733 + 77);
    float d = length(fract(q) - 0.15 - 0.7 * r) / scale;
    float bright = pow(m, 14.0) * (k == 0 ? 3.0 : 1.0);
    vec3 tint = mix(vec3(1.0, 0.82, 0.65), vec3(0.72, 0.83, 1.0), hash1(i + 5));
    sum += tint * bright * exp(-pow(d / 0.00052, 2.0));
  }
  // The Milky Way, rising from the left.
  float band = dot(p - vec2(-0.32, 0.34), normalize(vec2(0.82, -0.57)));
  float n = fbm(p * 5.0 + 3.0, 7), dust = fbm(p * 9.0 + 21.0, 7);
  float way = exp(-pow((band + 0.05 * n) / 0.13, 2.0)) * (0.55 + 0.7 * n) * smoothstep(0.42, -0.25, dust - 0.25 * exp(-pow(band / 0.045, 2.0)));
  return sum * 0.09 + max(way, 0.0) * vec3(0.0085, 0.0095, 0.0125);
}

// ---------------------------------------------------------------- picture

void main() {
  vec2 uv = (gl_FragCoord.xy + uJitter) / uRes;
  vec2 screen = mix(uView.xy, uView.zw, uv);
  vec3 ro = vec3(0.0, EYE, 0.0);
  vec3 rd = normalize(vec3(screen, 1.0));
  float seed = float(pcg(uint(gl_FragCoord.x) + pcg(uint(gl_FragCoord.y) + pcg(uint(uJitter.x * 65536.0 + 40000.0))))) / 4294967295.0;

  vec3 lost;
  vec3 skyUp = air(normalize(vec3(0.0, 1.0, 0.25)), 1e6, lost) * 2.2 + uNight * vec3(0.0010, 0.0014, 0.0022);
  vec3 sunHere = lightThrough(vec3(0.0, GROUND + 0.1, 0.0)) * uSunLight;

  vec3 skyDir = normalize(vec3(rd.x, max(rd.y, 0.0012), rd.z));
  float kind;
  float house = towerHit(ro, rd, kind);
  float land = landHit(ro, rd);

  if (house > 0.0 && (land < 0.0 || house < land) || land > 0.0) {
    bool built = house > 0.0 && (land < 0.0 || house < land);
    float t = built ? house : land;
    vec3 p = ro + rd * t, n, base;
    float open = 1.0, leaf = 0.0;
    vec3 glow = vec3(0.0);
    if (built) {
      n = towerNormal(p);
      base = kind == 1.0 ? vec3(0.78, 0.76, 0.72) : kind == 2.0 ? vec3(0.10, 0.13, 0.19) : kind == 3.0 ? vec3(0.09) :
             kind == 4.0 ? vec3(0.16, 0.19, 0.21) : kind == 5.0 ? vec3(0.20, 0.085, 0.06) : vec3(0.05);
      base *= 0.86 + 0.14 * noise(vec2(p.x * 1.3 + p.z, p.y * 0.35));
      open = 0.65 + 0.35 * clamp(n.y + 0.5, 0.0, 1.0);
      if (kind == 6.0) glow = uWindows * vec3(1.0, 0.56, 0.20);
    } else {
      vec4 here = landAt(p.xz);
      float h = here.y;
      // Not blended between texels: two numbers share this channel.
      float packed_ = texelFetch(uLand, ivec2((p.xz - MAP_AT) / MAP_SIZE * vec2(textureSize(uLand, 0))), 0).w;
      float steep = floor(packed_) / 32.0, w = fract(packed_) / 0.98;
      n = surfaceNormal(p.xz, mix(0.9, 0.55, w));
      vec2 crown = crowns(p.xz, 9.0);
      // Rock: warm basalt with bedding planes, darker where the sea wets it.
      float bed = noise(vec2(p.y * 0.42 + 3.0 * noise(p.xz / 60.0), 3.0)) * 0.5 + 0.5;
      vec3 rock = mix(vec3(0.105, 0.090, 0.078), vec3(0.235, 0.200, 0.165), bed * 0.6 + 0.4 * (0.5 + 0.5 * noise(p.xz / 7.0)));
      rock *= mix(0.30, 1.0, smoothstep(1.0, 6.5, p.y + 1.5 * noise(p.xz / 5.0)));
      vec3 grass = mix(vec3(0.090, 0.105, 0.032), vec3(0.155, 0.140, 0.055), 0.5 + 0.5 * noise(p.xz / 23.0));
      float turf = smoothstep(0.75, 0.42, steep) * smoothstep(12.0, 20.0, p.y);
      vec3 trees = mix(vec3(0.016, 0.034, 0.012), vec3(0.048, 0.072, 0.020), crown.y);
      trees = mix(trees, vec3(0.085, 0.092, 0.030), smoothstep(0.86, 1.0, crown.y) * 0.8);
      trees *= 0.75 + 0.5 * (0.5 + 0.5 * noise(p.xz / 130.0 + 5.0));
      base = mix(mix(rock, grass, turf), trees, w);
      leaf = w;
      // Hollows see less sky.
      float low = here.z;
      open = clamp(0.62 + (h - low) / 46.0, 0.22, 1.0);
      open *= mix(1.0, 0.30 + 0.75 * smoothstep(0.0, 0.85, crown.x), w);
    }
    float lit = landShadow(p + n * 1.5, seed);
    float direct = max(dot(n, uSunDir), 0.0);
    float back = pow(clamp(dot(rd, uSunDir), 0.0, 1.0), 3.0);
    vec3 light = sunHere * lit * (direct + leaf * (0.10 + 0.45 * back) * (0.4 + 0.6 * open));
    light += skyUp * PI * open * (0.55 + 0.45 * n.y);
    // Skylight from the side where the sun is, which is what draws the ridges at dawn.
    vec3 sideDir = normalize(vec3(uSunDir.x, 0.12, uSunDir.z));
    vec3 side = air(sideDir, 1e6, lost);
    light += side * 1.1 * open * max(0.0, 0.35 + 0.65 * dot(n, sideDir));
    // Held back like a photographer holds a bright sky, so the land keeps its detail.
    vec3 col = base / PI * light * uLift + glow;
    if (built && kind == 4.0) col += 0.25 * air(normalize(vec3(rd.x, 0.1, -rd.z)), 1e6, lost);
    vec3 through;
    vec3 veil = air(rd, t * 1e-3 * 2.6, through);
    color = vec4(col * through + veil, 1.0);
    return;
  }

  vec3 through;
  vec3 sky = air(skyDir, 1e6, through);
  vec3 behind = vec3(0.0);
  float mu = dot(rd, uSunDir);
  if (uNight > 0.5) {
    behind += stars(skyDir);
    // The moon, drawn a little larger than life, with its maria.
    float size = 0.0125;
    vec3 side = normalize(cross(vec3(0.0, 1.0, 0.0), uSunDir)), up = cross(uSunDir, side);
    vec2 m = vec2(dot(rd, side), dot(rd, up)) / size;
    float r = length(m);
    if (mu > 0.0 && r < 1.08) {
      float limb = smoothstep(1.02, 0.97, r);
      float maria = smoothstep(-0.15, 0.4, fbm(m * 1.25 + 2.6, 6));
      float speck = 0.92 + 0.16 * fbm(m * 6.0, 5);
      behind = mix(behind, vec3(1.0, 0.95, 0.86) * mix(0.80, 0.42, maria) * speck * sqrt(max(0.05, 1.0 - 0.55 * r * r)) * 1.0, limb);
    }
    sky += vec3(0.0006, 0.0009, 0.0015) * (1.0 + 1.6 * exp(-rd.y * 9.0));
  } else {
    behind += uSunLight * smoothstep(0.99994, 0.99997, mu) * 60.0;
  }
  vec3 col = sky + behind * through;

  float ice = cirrus(skyDir);
  if (ice > 0.0) {
    float km = ball(vec3(0.0, GROUND, 0.0), skyDir, GROUND + 8.5).y;
    vec3 lit = lightThrough(vec3(0.0, GROUND, 0.0) + skyDir * km) * uSunLight;
    vec3 near;
    vec3 veil = air(skyDir, km, near);
    vec3 glow = lit * (0.11 + 0.9 * hg(mu, 0.72)) + skyUp * 0.5;
    col = mix(col, glow * near + veil, ice * 0.62);
  }

  float km;
  vec4 c = clouds(skyDir, seed, skyUp, km);
  if (c.a < 0.999) {
    vec3 near;
    vec3 veil = air(skyDir, km, near);
    col = col * c.a + c.rgb * near + veil * (1.0 - c.a);
  }

  // Islands on the horizon, seen mostly as air.
  for (int k = 0; k < 3; k++) {
    float seedK = float(k) * 13.7 + 2.0;
    vec3 shape = k == 0 ? vec3(-0.20, 0.13, 0.030) : k == 1 ? vec3(-0.62, 0.20, 0.052) : vec3(-0.80, 0.17, 0.098);
    float distKm = k == 0 ? 30.0 : k == 1 ? 17.0 : 9.0;
    float top = farRidge(screen.x, seedK, shape.x, shape.y, shape.z);
    float e = 0.012;
    float slope = (farRidge(screen.x + e, seedK, shape.x, shape.y, shape.z) - farRidge(screen.x - e, seedK, shape.x, shape.y, shape.z)) / (2.0 * e);
    float cover = smoothstep(0.0006, -0.0006, screen.y - top);
    if (cover > 0.0) {
      float grain = fbm(vec2(screen.x * 85.0 + 2.0 * noise(screen * 40.0), screen.y * 95.0) + seedK, 7);
      vec3 n = normalize(vec3(-clamp(slope, -0.6, 0.6) * 0.5 + grain * 1.8, 1.0, -0.8 + grain));
      vec3 base = mix(vec3(0.05, 0.055, 0.03), vec3(0.14, 0.12, 0.10), smoothstep(-0.1, 0.5, grain));
      vec3 lit = base / PI * (sunHere * max(dot(n, uSunDir), 0.0) + skyUp * PI * 0.8);
      vec3 near;
      vec3 veil = air(skyDir, distKm * 1.25, near);
      col = mix(col, lit * near + veil, cover);
    }
  }
  color = vec4(col, 1.0);
}
#endif
