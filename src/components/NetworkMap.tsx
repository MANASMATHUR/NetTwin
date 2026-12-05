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
  parent_id: string | null;
  backup_parent_id: string | null;
  status: string;
  current_kpi: {
    timestamp: string;
    tick: number;
    traffic_mbps: number;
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
  link_type: "primary" | "backup";
  capacity_mbps: number;
  base_latency_ms: number;
  utilization_pct: number | null;
  status: "active" | "inactive" | "faulted";
  active_fault: {
    fault_id: string;
    fault_type: string;
    severity: number;
    description: string;
  } | null;
}

interface NetworkMapProps {
  nodes: NetNode[];
  links: NetLink[];
  selectedNodeId: string | null;
  rootCauseId: string | null;
  affectedNodeIds: string[];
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
  rootCauseId,
  affectedNodeIds,
  onSelectNode,
}: NetworkMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const markersRef = useRef<maplibregl.Marker[]>([]);
  const popupRef = useRef<maplibregl.Popup | null>(null);
  const linkEventsRef = useRef(false);
  const linksRef = useRef(links);
  const nodesRef = useRef(nodes);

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
      popupRef.current?.remove();
      popupRef.current = null;
      map.remove();
      mapRef.current = null;
      linkEventsRef.current = false;
    };
  }, []);

  useEffect(() => {
    linksRef.current = links;
    nodesRef.current = nodes;
    const map = mapRef.current;
    if (!map) return;

    const updateLayers = () => {
      const nodeMap = new Map(nodes.map((n) => [n.id, n]));
      const affectedNodeSet = new Set(affectedNodeIds);
      const lineFeatures = links
        .filter((l) => l.active || l.id === rootCauseId)
        .map((l) => {
          const src = nodeMap.get(l.source_id);
          const dst = nodeMap.get(l.target_id);
          if (!src || !dst) return null;
          const isDegraded = dst.status !== "normal";
          const isRootCause = l.id === rootCauseId;
          const isAffectedConnection = affectedNodeSet.has(src.id) || affectedNodeSet.has(dst.id);
          return {
            type: "Feature" as const,
            properties: {
              id: l.id,
              color: isRootCause
                ? "#8f3026"
                : l.active_fault
                ? "#a83224"
                : isAffectedConnection
                  ? "#c17b18"
                  : src.id === selectedNodeId || dst.id === selectedNodeId
                    ? "#24796e"
                    : isDegraded
                      ? "#bd5b25"
                      : l.is_backup
                        ? "#6c8f89"
                        : "#77817a",
              width: isRootCause || l.active_fault
                ? 5
                : isAffectedConnection
                  ? 3.4
                : src.id === selectedNodeId || dst.id === selectedNodeId
                  ? 3.2
                  : isDegraded
                    ? 2.5
                    : l.is_backup
                      ? 1.25
                      : 1.8,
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

      if (!linkEventsRef.current && map.getLayer("network-links-layer")) {
        map.on("click", "network-links-layer", (event) => {
          const feature = event.features?.[0];
          const linkId = feature?.properties?.id;
          if (typeof linkId !== "string") return;
          const link = linksRef.current.find((item) => item.id === linkId);
          if (!link) return;
          const sourceNode = nodesRef.current.find((item) => item.id === link.source_id);
          const targetNode = nodesRef.current.find((item) => item.id === link.target_id);
          const content = document.createElement("div");
          content.style.cssText = "font:12px/1.45 Arial,sans-serif;color:#292d28;min-width:190px;max-width:260px";
          const title = document.createElement("strong");
          title.textContent = link.id;
          title.style.display = "block";
          title.style.marginBottom = "7px";
          content.append(title);
          const addRow = (label: string, value: string) => {
            const row = document.createElement("div");
            row.style.cssText = "display:flex;justify-content:space-between;gap:14px;border-top:1px solid #e5e3dc;padding:4px 0";
            const key = document.createElement("span");
            key.style.color = "#6c7069";
            key.textContent = label;
            const detail = document.createElement("span");
            detail.style.textAlign = "right";
            detail.textContent = value;
            row.append(key, detail);
            content.append(row);
          };
          const sourceName = sourceNode ? `${sourceNode.name} (${sourceNode.id})` : link.source_id;
          const targetName = targetNode ? `${targetNode.name} (${targetNode.id})` : link.target_id;
          addRow("Endpoints", `${sourceName} → ${targetName}`);
          addRow("Link type", link.link_type === "backup" ? "Backup path" : "Primary path");
          addRow("Capacity", `${link.capacity_mbps.toLocaleString()} Mbps`);
          addRow("Utilization", link.utilization_pct == null ? "Unavailable" : `${link.utilization_pct.toFixed(2)}%`);
          addRow("Status", link.status);
          if (link.active_fault) {
            addRow("Active fault", `${link.active_fault.fault_type} · ${Math.round(link.active_fault.severity * 100)}%`);
            const description = document.createElement("div");
            description.style.cssText = "border-top:1px solid #e5e3dc;padding-top:5px;color:#7f372b";
            description.textContent = link.active_fault.description;
            content.append(description);
          }

          popupRef.current?.remove();
          const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true, maxWidth: "280px" });
          popupRef.current = popup;
          const closeOnEscape = (keyEvent: KeyboardEvent) => {
            if (keyEvent.key === "Escape") popup.remove();
          };
          document.addEventListener("keydown", closeOnEscape);
          popup.once("close", () => {
            document.removeEventListener("keydown", closeOnEscape);
            if (popupRef.current === popup) popupRef.current = null;
          });
          popup
            .setLngLat(event.lngLat)
            .setDOMContent(content)
            .addTo(map);
        });
        map.on("mouseenter", "network-links-layer", () => { map.getCanvas().style.cursor = "pointer"; });
        map.on("mouseleave", "network-links-layer", () => { map.getCanvas().style.cursor = ""; });
        linkEventsRef.current = true;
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
      el.setAttribute("aria-pressed", String(isSelected));
      const isRootCause = node.id === rootCauseId;
      const isAffected = affectedNodeIds.includes(node.id);
      el.dataset.rootCause = String(isRootCause);
      el.dataset.affected = String(isAffected);
      if (isRootCause) {
        el.style.outline = "3px solid #8f3026";
        el.style.outlineOffset = "3px";
        el.title = `Root cause: ${node.id} (${node.node_type}) - ${node.status}`;
      } else if (isAffected) {
        el.style.outline = "2px solid #d28b24";
        el.style.outlineOffset = "2px";
      }
      el.onclick = (event) => {
        event.stopPropagation();
        onSelectNode(node.id);
      };

      const marker = new maplibregl.Marker({ element: el })
        .setLngLat([node.lon, node.lat])
        .addTo(map);
      markersRef.current.push(marker);
    });
  }, [nodes, links, selectedNodeId, rootCauseId, affectedNodeIds, onSelectNode]);

  return <div ref={containerRef} className="w-full h-full min-h-[420px] border border-stone-300" />;
}
