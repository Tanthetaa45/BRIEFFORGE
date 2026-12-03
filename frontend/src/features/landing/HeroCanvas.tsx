/*
 * WHAT THIS FILE IS FOR
 *   Lazy-loaded Three.js 3D packaging carton & particle field background for the Hero section.
 *   Reacts smoothly to pointer movement and scroll; caps pixel ratio, pauses when tab is hidden,
 *   respects prefers-reduced-motion, falls back gracefully if WebGL is unavailable, and disposes all
 *   GPU resources on unmount.
 *
 * WHERE IT SITS IN THE WORKFLOW
 *   Lazy-loaded by LandingPage for the hero section; styled by landing.module.css.
 *
 * ON THE FRONTEND
 *   The animated 3D carton and particles behind the landing-page headline.
 */
"use client";

import { useEffect, useRef, useSyncExternalStore } from "react";
import * as THREE from "three";
import styles from "./landing.module.css";

function supportsWebGL(): boolean {
  if (typeof window === "undefined") return true;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    return false;
  }
}

function subscribeNoop(): () => void {
  return () => {};
}

export function HeroCanvas() {
  const containerRef = useRef<HTMLDivElement>(null);
  const webglAvailable = useSyncExternalStore(
    subscribeNoop,
    supportsWebGL,
    () => true,
  );

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !webglAvailable) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: "high-performance",
      });
    } catch {
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    renderer.setPixelRatio(dpr);
    renderer.setSize(container.clientWidth, container.clientHeight);
    renderer.setClearColor(0x000000, 0);
    container.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(
      46,
      Math.max(container.clientWidth, 1) / Math.max(container.clientHeight, 1),
      0.1,
      100,
    );
    camera.position.set(0, 0.2, 6.4);

    // 3D Packaging Carton Group (represents folded retail carton + panel dielines)
    const packGroup = new THREE.Group();
    packGroup.position.set(1.78, 0.05, 0);
    scene.add(packGroup);

    const outerGeo = new THREE.BoxGeometry(1.92, 2.58, 0.84);
    const outerEdges = new THREE.EdgesGeometry(outerGeo);
    const outerMat = new THREE.LineBasicMaterial({
      color: 0xfbcfe8, // Crisp baby pink carton dieline
      transparent: true,
      opacity: 0.94,
    });
    const outerWire = new THREE.LineSegments(outerEdges, outerMat);
    packGroup.add(outerWire);

    const bodyMat = new THREE.MeshBasicMaterial({
      color: 0x16040a, // Deep obsidian-crimson translucent shell
      transparent: true,
      opacity: 0.62,
    });
    const bodyMesh = new THREE.Mesh(outerGeo, bodyMat);
    packGroup.add(bodyMesh);

    const innerGeo = new THREE.BoxGeometry(1.6, 2.22, 0.56);
    const innerMat = new THREE.MeshBasicMaterial({
      color: 0xdc143c, // Glowing crimson core
      transparent: true,
      opacity: 0.24,
      wireframe: false,
    });
    const innerCore = new THREE.Mesh(innerGeo, innerMat);
    packGroup.add(innerCore);

    const innerEdges = new THREE.EdgesGeometry(innerGeo);
    const innerEdgeMat = new THREE.LineBasicMaterial({
      color: 0xfb7185, // Rose-crimson inner edge
      transparent: true,
      opacity: 0.65,
    });
    packGroup.add(new THREE.LineSegments(innerEdges, innerEdgeMat));

    // Front artwork panel inset trim, brand seal & net-weight strip (mirrors pack typography layout)
    const frontFrameGeo = new THREE.EdgesGeometry(new THREE.PlaneGeometry(1.56, 2.18));
    const frontFrameMat = new THREE.LineBasicMaterial({
      color: 0xf43f5e,
      transparent: true,
      opacity: 0.85,
    });
    const frontFrame = new THREE.LineSegments(frontFrameGeo, frontFrameMat);
    frontFrame.position.set(0, 0, 0.425);
    packGroup.add(frontFrame);

    const sealGeo = new THREE.RingGeometry(0.32, 0.37, 48);
    const sealMat = new THREE.MeshBasicMaterial({
      color: 0xf9a8d4,
      transparent: true,
      opacity: 0.85,
      side: THREE.DoubleSide,
    });
    const sealRing = new THREE.Mesh(sealGeo, sealMat);
    sealRing.position.set(0, 0.28, 0.43);
    packGroup.add(sealRing);

    const weightStripGeo = new THREE.EdgesGeometry(new THREE.PlaneGeometry(1.18, 0.26));
    const weightStripMat = new THREE.LineBasicMaterial({
      color: 0xfbcfe8,
      transparent: true,
      opacity: 0.9,
    });
    const weightStrip = new THREE.LineSegments(weightStripGeo, weightStripMat);
    weightStrip.position.set(0, -0.72, 0.43);
    packGroup.add(weightStrip);

    // Side Nutrition Facts & barcode wireframe trim
    const sidePanelGeo = new THREE.EdgesGeometry(new THREE.PlaneGeometry(0.58, 1.85));
    const sidePanel = new THREE.LineSegments(sidePanelGeo, frontFrameMat);
    sidePanel.rotation.y = Math.PI / 2;
    sidePanel.position.set(0.965, 0.08, 0);
    packGroup.add(sidePanel);

    const barcodeGeo = new THREE.EdgesGeometry(new THREE.PlaneGeometry(0.46, 0.24));
    const barcodeBox = new THREE.LineSegments(barcodeGeo, weightStripMat);
    barcodeBox.rotation.y = Math.PI / 2;
    barcodeBox.position.set(-0.965, -0.72, 0);
    packGroup.add(barcodeBox);

    // Orbiting highlight ring (represents ripple effect propagation around pack)
    const ringGeo = new THREE.TorusGeometry(1.98, 0.014, 12, 96);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0xfbcfe8, // Soft baby pink halo ring
      transparent: true,
      opacity: 0.55,
    });
    const ring = new THREE.Mesh(ringGeo, ringMat);
    ring.rotation.x = Math.PI * 0.38;
    ring.rotation.y = Math.PI * 0.15;
    packGroup.add(ring);

    // Floating particle constellation
    const isLowPower = (navigator.hardwareConcurrency || 4) <= 2;
    const count = isLowPower ? 140 : 320;
    const positions = new Float32Array(count * 3);
    const colors = new Float32Array(count * 3);
    const c1 = new THREE.Color(0xe11d48); // Crimson
    const c2 = new THREE.Color(0xf9a8d4); // Baby pink
    const c3 = new THREE.Color(0xfbcfe8); // Soft blush pink

    for (let i = 0; i < count; i++) {
      positions[i * 3] = (Math.random() - 0.5) * 14;
      positions[i * 3 + 1] = (Math.random() - 0.5) * 8;
      positions[i * 3 + 2] = (Math.random() - 0.5) * 6 - 1;
      const picked = i % 3 === 0 ? c1 : i % 3 === 1 ? c2 : c3;
      colors[i * 3] = picked.r;
      colors[i * 3 + 1] = picked.g;
      colors[i * 3 + 2] = picked.b;
    }

    const particlesGeo = new THREE.BufferGeometry();
    particlesGeo.setAttribute("position", new THREE.BufferAttribute(positions, 3));
    particlesGeo.setAttribute("color", new THREE.BufferAttribute(colors, 3));

    const particlesMat = new THREE.PointsMaterial({
      size: 0.045,
      vertexColors: true,
      transparent: true,
      opacity: 0.72,
    });
    const particles = new THREE.Points(particlesGeo, particlesMat);
    scene.add(particles);

    let pointerX = 0;
    let pointerY = 0;
    let scrollFactor = 0;

    const applyPalette = () => {
      const dark = document.documentElement.classList.contains("dark");
      outerMat.color.setHex(dark ? 0xfbcfe8 : 0x14070c);
      outerMat.opacity = dark ? 0.94 : 0.88;
      bodyMat.color.setHex(dark ? 0x16040a : 0xffb3d6);
      bodyMat.opacity = dark ? 0.62 : 0.42;
      innerMat.color.setHex(dark ? 0xdc143c : 0xe11d48);
      innerMat.opacity = dark ? 0.24 : 0.22;
      innerEdgeMat.color.setHex(dark ? 0xfb7185 : 0x9f1239);
      frontFrameMat.color.setHex(dark ? 0xf43f5e : 0xbe123c);
      sealMat.color.setHex(dark ? 0xf9a8d4 : 0xdc143c);
      weightStripMat.color.setHex(dark ? 0xfbcfe8 : 0x14070c);
      ringMat.color.setHex(dark ? 0xfbcfe8 : 0x9f1239);
      ringMat.opacity = dark ? 0.55 : 0.45;
    };

    applyPalette();
    const themeObserver = new MutationObserver(applyPalette);
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class"],
    });

    const onPointerMove = (e: PointerEvent) => {
      pointerX = (e.clientX / Math.max(window.innerWidth, 1) - 0.5) * 2;
      pointerY = (e.clientY / Math.max(window.innerHeight, 1) - 0.5) * 2;
    };

    const onScroll = () => {
      scrollFactor = Math.min(window.scrollY / 900, 1.5);
    };

    const onResize = () => {
      if (!container) return;
      const w = Math.max(container.clientWidth, 1);
      const h = Math.max(container.clientHeight, 1);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);
      // Center carton behind copy on narrow screens
      packGroup.position.x = w < 900 ? 0 : 1.75;
    };

    onResize();
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onResize);

    const disposeAll = (forceLoss: boolean) => {
      themeObserver.disconnect();
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("scroll", onScroll);
      window.removeEventListener("resize", onResize);
      outerGeo.dispose();
      outerEdges.dispose();
      outerMat.dispose();
      bodyMat.dispose();
      innerGeo.dispose();
      innerMat.dispose();
      innerEdges.dispose();
      innerEdgeMat.dispose();
      frontFrameGeo.dispose();
      frontFrameMat.dispose();
      sealGeo.dispose();
      sealMat.dispose();
      weightStripGeo.dispose();
      weightStripMat.dispose();
      sidePanelGeo.dispose();
      barcodeGeo.dispose();
      ringGeo.dispose();
      ringMat.dispose();
      particlesGeo.dispose();
      particlesMat.dispose();
      renderer.dispose();
      if (forceLoss) {
        renderer.forceContextLoss();
      }
      renderer.domElement.remove();
    };

    // Render one clean static frame for reduced-motion users
    if (reducedMotion) {
      packGroup.rotation.set(0.25, -0.45, 0.08);
      renderer.render(scene, camera);
      return () => {
        disposeAll(false);
      };
    }

    let rafId = 0;
    let paused = document.hidden;
    let elapsed = 0;
    let lastFrameMs = performance.now();

    const animate = () => {
      if (paused) return;
      rafId = window.requestAnimationFrame(animate);
      const nowMs = performance.now();
      const dt = Math.min((nowMs - lastFrameMs) / 1000, 0.1);
      lastFrameMs = nowMs;
      elapsed += dt;

      const targetRotY = -0.4 + pointerX * 0.35 + elapsed * 0.18;
      const targetRotX = 0.22 + pointerY * 0.2 + scrollFactor * 0.35;

      packGroup.rotation.y += (targetRotY - packGroup.rotation.y) * 0.05;
      packGroup.rotation.x += (targetRotX - packGroup.rotation.x) * 0.05;
      packGroup.position.y = 0.1 + Math.sin(elapsed * 1.1) * 0.12 - scrollFactor * 0.8;

      ring.rotation.z = elapsed * 0.25;
      particles.rotation.y = elapsed * 0.03 + pointerX * 0.08;
      particles.rotation.x = pointerY * 0.05 - scrollFactor * 0.12;

      renderer.render(scene, camera);
    };

    const onVisibilityChange = () => {
      if (document.hidden) {
        paused = true;
        window.cancelAnimationFrame(rafId);
      } else {
        paused = false;
        lastFrameMs = performance.now();
        animate();
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    animate();

    return () => {
      paused = true;
      window.cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      disposeAll(true);
    };
    }, [webglAvailable]);

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className="pointer-events-none absolute inset-0 z-0 overflow-hidden"
    >
      {!webglAvailable ? <div className={styles.fallbackMesh} /> : null}
    </div>
  );
}
