"use client";

import { useEffect, useRef } from "react";
import * as maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

export interface NetNode {
  id: string;
  name: string;
  node_type: "core" | "aggregation" | "tower";
  region: string;
  lat: number;
  lon: number;
  capacity_mbps: number;
  status: string;
  current_kpi: {
    latency_ms: number;
    packet_loss_pct: number;
    prb_utilization: number;
    throughput_mbps: number;
    sinr_db: number;
  };
}

export interface NetLink {
  id: string;
  source_id: string;
  target_id: string;
  is_backup: boolean;
  active: boolean;
}

interface NetworkMapProps {
  nodes: NetNode[];
  links: NetLink[];
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
}

const STATUS_COLOR: Record<string, string> = {
  normal: "#167c70",
  low: "#c17b18",
  medium: "#c17b18",
  high: "#bd5b25",
  critical: "#9d3e2a",
};

export default function NetworkMap({
  nodes,
  links,
  selectedNodeId,
  onSelectNode,
}: NetworkMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    if (typeof (maplibregl as unknown as { setWorkerUrl?: (u: string) => void }).setWorkerUrl === "function") {
      (maplibregl as unknown as { setWorkerUrl: (u: string) => void }).setWorkerUrl("/maplibre-gl-csp-worker.js");
    }

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [77.63, 12.975],
      zoom: 11.4,
    });

    map.addControl(new maplibregl.NavigationControl(), "top-right");
    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const updateLayers = () => {
      const nodeMap = new Map(nodes.map((n) => [n.id, n]));
      const lineFeatures = links
        .filter((l) => l.active)
        .map((l) => {
          const src = nodeMap.get(l.source_id);
          const dst = nodeMap.get(l.target_id);
          if (!src || !dst) return null;
          const isDegraded = dst.status !== "normal";
          return {
            type: "Feature" as const,
            properties: {
              id: l.id,
              color: isDegraded ? "#bd5b25" : l.is_backup ? "#6c8f89" : "#77817a",
              width: isDegraded ? 2.5 : l.is_backup ? 1.25 : 1.8,
            },
            geometry: {
              type: "LineString" as const,
              coordinates: [
                [src.lon, src.lat],
                [dst.lon, dst.lat],
              ],
            },
          };
        })
        .filter(Boolean);

      const geojson = {
        type: "FeatureCollection" as const,
        features: lineFeatures as GeoJSON.Feature[],
      };

      const source = map.getSource("network-links") as maplibregl.GeoJSONSource | undefined;
      if (source) {
        source.setData(geojson);
      } else {
        map.addSource("network-links", { type: "geojson", data: geojson });
        map.addLayer({
          id: "network-links-layer",
          type: "line",
          source: "network-links",
          paint: {
            "line-color": ["get", "color"],
            "line-width": ["get", "width"],
            "line-opacity": 0.82,
          },
        });
      }
    };

    if (map.isStyleLoaded()) {
      updateLayers();
    } else {
      map.once("load", updateLayers);
    }

    // Update markers
    markersRef.current.forEach((m) => m.remove());
    markersRef.current = [];

    nodes.forEach((node) => {
      const el = document.createElement("button");
      const size = node.node_type === "core" ? 16 : node.node_type === "aggregation" ? 13 : 10;
      const color = STATUS_COLOR[node.status] || "#167c70";
      const isSelected = node.id === selectedNodeId;

      el.style.width = `${size}px`;
      el.style.height = `${size}px`;
      el.style.borderRadius = node.node_type === "core" ? "3px" : "9999px";
      el.style.backgroundColor = color;
      el.style.border = isSelected ? "2.5px solid #30342f" : "1.5px solid #fbfaf7";
      el.style.boxShadow = "0 1px 3px rgba(0,0,0,0.25)";
      el.style.cursor = "pointer";
      el.title = `${node.id} (${node.node_type}) - ${node.status}`;
      el.setAttribute("aria-label", `Select ${node.node_type} ${node.id}, status ${node.status}`);
      el.onclick = () => onSelectNode(node.id);

      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([node.lon, node.lat])
        .addTo(map);
      markersRef.current.push(marker);
    });
  }, [nodes, links, selectedNodeId, onSelectNode]);

  return <div ref={containerRef} className="w-full h-full min-h-[420px] border border-stone-300" />;
}
