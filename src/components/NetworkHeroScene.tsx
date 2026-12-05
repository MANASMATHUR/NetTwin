"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

const NODE_NAMES = ["TOWER-01", "AGG-01", "TOWER-02", "CORE-01", "AGG-02", "AGG-03", "TOWER-03", "CORE-02", "AGG-04", "TOWER-04", "TOWER-05"];
const POSITIONS: [number, number, number][] = [
  [-5.7, -1.25, -.4], [-4.05, .1, .25], [-3.1, -1.5, -.2], [-2.05, 1.05, .1], [-.9, -.1, -.1], [.35, .75, .4], [1.4, -1.2, -.3], [2.25, 1.1, .2], [3.1, -.2, -.15], [4.45, .55, .3], [5.5, -1, -.25],
];
const EDGES: [number, number][] = [[0,1],[0,2],[1,2],[1,3],[1,4],[2,4],[3,4],[3,5],[4,5],[4,6],[5,6],[5,7],[5,8],[6,8],[7,8],[7,9],[8,9],[8,10],[9,10]];

export default function NetworkHeroScene({ fallback }: { fallback: ReactNode }) {
  const hostRef = useRef<HTMLDivElement | null>(null);
  const fallbackRef = useRef<HTMLDivElement | null>(null);
  const [selectedNode, setSelectedNode] = useState("CORE-01");
  const [sceneReady, setSceneReady] = useState(false);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let cancelled = false;
    let frame = 0;
    let active = true;
    let renderer: import("three").WebGLRenderer | null = null;
    let scene: import("three").Scene | null = null;
    let timer: import("three").Timer | null = null;
    let observer: IntersectionObserver | null = null;
    let removePointerEvents: (() => void) | null = null;
    let selectedIndex = 3;
    let hoveredIndex = -1;

    const mount = async () => {
      let THREE: typeof import("three");
      try {
        THREE = await import("three");
      } catch {
        return;
      }
      if (cancelled) return;
      try {
        renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" });
      } catch {
        return;
      }
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
      renderer.setSize(host.clientWidth, host.clientHeight, false);
      renderer.outputColorSpace = THREE.SRGBColorSpace;
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      host.appendChild(renderer.domElement);
      if (fallbackRef.current) fallbackRef.current.style.opacity = "0";
      setSceneReady(true);

      scene = new THREE.Scene();
      const camera = new THREE.PerspectiveCamera(37, host.clientWidth / Math.max(1, host.clientHeight), .1, 80);
      camera.position.set(0, 0, 15.3);
      scene.add(new THREE.AmbientLight(0xd7ddcb, 1.2));
      const key = new THREE.DirectionalLight(0xe8c891, 2.5);
      key.position.set(-3, 6, 8);
      scene.add(key);
      const fill = new THREE.PointLight(0x81977c, 15, 18);
      fill.position.set(4, -2, 5);
      scene.add(fill);

      const network = new THREE.Group();
      scene.add(network);
      const nodeMeshes: import("three").Mesh[] = [];
      const nodeMaterials: import("three").MeshStandardMaterial[] = [];
      const edgeMaterials: import("three").LineBasicMaterial[] = [];
      EDGES.forEach(([from, to], edgeIndex) => {
        const start = new THREE.Vector3(...POSITIONS[from]);
        const end = new THREE.Vector3(...POSITIONS[to]);
        const targetOpacity = edgeIndex === 6 ? .9 : .4;
        const material = new THREE.LineBasicMaterial({ color: edgeIndex === 6 ? 0xc36242 : edgeIndex > 7 && edgeIndex < 14 ? 0xb78a52 : 0x9da991, transparent: true, opacity: 0 });
        material.userData.targetOpacity = targetOpacity;
        material.userData.revealDelay = edgeIndex * .055;
        const line = new THREE.Line(
          new THREE.BufferGeometry().setFromPoints([start, end]),
          material,
        );
        network.add(line);
        edgeMaterials.push(material);
      });
      POSITIONS.forEach(([x,y,z], index) => {
        const radius = index === 3 || index === 7 ? .16 : index === 1 || index === 4 || index === 5 || index === 8 ? .13 : .095;
        const geometry = new THREE.SphereGeometry(radius, 20, 16);
        const color = index === 3 ? 0xc45e40 : index === 4 || index === 5 || index === 8 ? 0xc29655 : 0x86a18a;
        const material = new THREE.MeshStandardMaterial({ color, emissive: color, emissiveIntensity: index === 3 ? .65 : .2, roughness: .32, metalness: .2, transparent: true, opacity: 0 });
        material.userData.revealDelay = index * .075;
        const mesh = new THREE.Mesh(geometry, material);
        mesh.position.set(x, y, z);
        mesh.scale.setScalar(.05);
        mesh.userData.nodeIndex = index;
        network.add(mesh);
        nodeMeshes.push(mesh);
        nodeMaterials.push(material);
        if (index === 3) {
          const ring = new THREE.Mesh(new THREE.TorusGeometry(.32, .012, 8, 48), new THREE.MeshBasicMaterial({ color: 0xc45e40, transparent: true, opacity: .8 }));
          ring.position.copy(mesh.position);
          network.add(ring);
        }
      });

      const grid = new THREE.GridHelper(14, 28, 0x667364, 0x566455);
      grid.rotation.x = Math.PI / 2;
      grid.position.z = -1.15;
      const gridMaterials = Array.isArray(grid.material) ? grid.material : [grid.material];
      gridMaterials.forEach((material) => { material.transparent = true; material.opacity = .12; });
      network.add(grid);

      const raycaster = new THREE.Raycaster();
      const pointer = new THREE.Vector2();
      const updateNodeEmissive = () => nodeMaterials.forEach((material, index) => {
        material.emissiveIntensity = index === selectedIndex ? .75 : index === hoveredIndex ? .55 : index === 3 ? .65 : .2;
      });
      const onPointerMove = (event: PointerEvent) => {
        const rect = renderer!.domElement.getBoundingClientRect();
        pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
        raycaster.setFromCamera(pointer, camera);
        const hit = raycaster.intersectObjects(nodeMeshes)[0]?.object as import("three").Mesh | undefined;
        hoveredIndex = typeof hit?.userData.nodeIndex === "number" ? hit.userData.nodeIndex as number : -1;
        updateNodeEmissive();
        renderer!.domElement.style.cursor = hoveredIndex >= 0 ? "pointer" : "grab";
      };
      const onPointerDown = (event: PointerEvent) => {
        const rect = renderer!.domElement.getBoundingClientRect();
        pointer.set(((event.clientX - rect.left) / rect.width) * 2 - 1, -((event.clientY - rect.top) / rect.height) * 2 + 1);
        raycaster.setFromCamera(pointer, camera);
        const hit = raycaster.intersectObjects(nodeMeshes)[0]?.object as import("three").Mesh | undefined;
        if (typeof hit?.userData.nodeIndex !== "number") return;
        const index = hit.userData.nodeIndex as number;
        selectedIndex = index;
        setSelectedNode(NODE_NAMES[index]);
        updateNodeEmissive();
      };
      renderer.domElement.addEventListener("pointermove", onPointerMove);
      renderer.domElement.addEventListener("pointerdown", onPointerDown);
      removePointerEvents = () => {
        renderer?.domElement.removeEventListener("pointermove", onPointerMove);
        renderer?.domElement.removeEventListener("pointerdown", onPointerDown);
      };

      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      timer = new THREE.Timer();
      timer.connect(document);
      const render = () => {
        if (cancelled || !active) { frame = 0; return; }
        if (renderer && scene) {
          timer?.update();
          const elapsed = reducedMotion ? Number.POSITIVE_INFINITY : timer?.getElapsed() ?? 0;
          edgeMaterials.forEach((material) => { material.opacity = Math.min(1, (elapsed - material.userData.revealDelay) * 2.7) * material.userData.targetOpacity; });
          nodeMaterials.forEach((material, index) => {
            const reveal = Math.min(1, (elapsed - material.userData.revealDelay) * 3.5);
            material.opacity = reveal;
            nodeMeshes[index].scale.setScalar(.05 + reveal * .95);
          });
          if (!reducedMotion) network.rotation.y = Math.sin(elapsed * .13) * .07;
          renderer.render(scene, camera);
        }
        frame = requestAnimationFrame(render);
      };
      observer = new IntersectionObserver(([entry]) => {
        active = entry.isIntersecting;
        if (active && !frame) { timer?.reset(); frame = requestAnimationFrame(render); }
        else if (!active && frame) { cancelAnimationFrame(frame); frame = 0; }
      });
      observer.observe(host);
      render();
      const resize = () => {
        if (!renderer || !host.clientWidth || !host.clientHeight) return;
        camera.aspect = host.clientWidth / host.clientHeight;
        camera.updateProjectionMatrix();
        renderer.setSize(host.clientWidth, host.clientHeight, false);
      };
      const resizeObserver = new ResizeObserver(resize);
      resizeObserver.observe(host);
      removePointerEvents = (() => {
        const prior = removePointerEvents;
        return () => { prior?.(); resizeObserver.disconnect(); };
      })();
    };

    void mount();
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
      observer?.disconnect();
      removePointerEvents?.();
      if (scene) scene.traverse((object) => {
        const mesh = object as import("three").Mesh;
        mesh.geometry?.dispose?.();
        const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
        materials.forEach((material) => material.dispose());
      });
      renderer?.dispose();
      renderer?.domElement.remove();
      timer?.dispose();
    };
  }, []);

  return <div ref={hostRef} className="network-scene" aria-label="Interactive illustrative 3D telecom topology">
    <div ref={fallbackRef} className="network-scene-fallback">{fallback}</div>
    {sceneReady && <div className="scene-node-label"><span className="legend-dot fault"/> SELECTED NODE <b>{selectedNode}</b><small>Illustrative topology · select a node</small></div>}
  </div>;
}
