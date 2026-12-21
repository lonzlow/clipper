import {
  PulsingBorderAspectRatios, ShaderFitOptions, ShaderMount, defaultObjectSizing,
  getShaderColorFromString, getShaderNoiseTexture, pulsingBorderFragmentShader,
} from "@paper-design/shaders";

/** The live background. Settings copied from shaders.paper.design/pulsing-border. */
function pulsingBorder(el: HTMLElement, noise: HTMLImageElement, scale: number) {
  const s = defaultObjectSizing;
  return new ShaderMount(el, pulsingBorderFragmentShader, {
    u_colors: ["#404445", "#ffffff"].map(getShaderColorFromString),
    u_colorsCount: 2,
    u_colorBack: getShaderColorFromString("#000000"),
    u_roundness: 0.25, u_softness: 0.75, u_thickness: 0.1, u_intensity: 0.2, u_bloom: 0.25,
    u_spots: 4, u_spotSize: 0.5, u_pulse: 0.25, u_smoke: 0.3, u_smokeSize: 0.6,
    u_marginLeft: 0, u_marginRight: 0, u_marginTop: 0, u_marginBottom: 0,
    u_aspectRatio: PulsingBorderAspectRatios.auto,
    u_noiseTexture: noise,
    u_fit: ShaderFitOptions[s.fit], u_scale: scale, u_rotation: s.rotation,
    u_offsetX: s.offsetX, u_offsetY: s.offsetY, u_originX: s.originX, u_originY: s.originY,
    u_worldWidth: s.worldWidth, u_worldHeight: s.worldHeight,
    // A soft glow does not need retina pixels: 1x, capped at 1280x720, keeps weak GPUs smooth.
  }, undefined, 0, 8000, 1, 1280 * 720);
}

async function start() {
  const hero = document.querySelector<HTMLElement>(".live-hero")!;
  const page = document.querySelector<HTMLElement>(".live-page")!;
  const noise = getShaderNoiseTexture()!;
  await noise.decode(); // the mount throws on a texture that has not loaded
  const heroGlow = pulsingBorder(hero, noise, 0.6);
  const pageGlow = pulsingBorder(page, noise, 1);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  let atHero = true;
  const update = () => {
    hero.classList.toggle("on", atHero);
    page.classList.toggle("on", !atHero);
    // Only the visible one animates; reduced motion shows a still frame.
    heroGlow.setSpeed(atHero && !still.matches ? 1 : 0);
    pageGlow.setSpeed(!atHero && !still.matches ? 1 : 0);
  };
  still.addEventListener("change", update);
  new IntersectionObserver(([copy]) => { atHero = copy.isIntersecting; update(); })
    .observe(document.querySelector(".spotlight")!);
}

start().catch(() => undefined); // no WebGL: the page stays plain black
