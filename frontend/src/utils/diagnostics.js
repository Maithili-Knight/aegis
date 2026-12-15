/**
 * Pure formatting helpers that turn dense backend diagnostic strings into
 * scannable structured bullets and operational labels without altering facts.
 */

export function formatDateTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString();
}

export function formatCompactDate(value) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleDateString();
}

export function parseAlertDescription(description) {
  if (!description || typeof description !== "string") {
    return { headline: "No detection details provided.", metrics: [], note: null };
  }
  const trimmed = description.trim();
  const noteMatch = trimmed.match(/Note:\s*(.+)$/i);
  const note = noteMatch ? noteMatch[1].trim() : null;
  const body = noteMatch ? trimmed.slice(0, noteMatch.index).trim() : trimmed;

  // Split multi-clause ML / anomaly descriptions into clean concise statements
  const sentences = body
    .split(/(?<=\.)\s+/)
    .map((s) => s.trim())
    .filter(Boolean);

  return {
    headline: sentences[0] || body,
    details: sentences.slice(1),
    note,
  };
}

export function recommendedAlertAction(alert) {
  if (!alert) return "Review telemetry";
  const type = String(alert.alert_type || "").toUpperCase();
  if (alert.status === "RESOLVED") return "Verified closed — no active dispatch needed";
  if (type.includes("CONFIG_MISSING")) {
    return "Configure active sensor threshold rule (Admin)";
  }
  if (type.includes("SEVERE")) {
    return "Dispatch urgent seal & hydraulic circuit inspection";
  }
  if (type.includes("THRESHOLD_TS")) {
    return "Inspect oil temperature & cooling circuit flow";
  }
  if (type.includes("THRESHOLD_VS")) {
    return "Check pump shaft alignment, bearings & cavitation";
  }
  if (type.includes("THRESHOLD_CE") || type.includes("THRESHOLD_SE")) {
    return "Inspect volumetric efficiency & internal leakage";
  }
  if (type.includes("ANOMALY")) {
    return "Cross-check sensor channels before fault escalation";
  }
  if (alert.status === "OPEN") {
    return "Acknowledge detection or create maintenance work order";
  }
  return "Monitor active work order & resolve once verified";
}

export function parseDiagnosticBullets(explanationText) {
  if (!explanationText || typeof explanationText !== "string") {
    return { summary: "", supporting: [], opposing: [], disclaimer: "" };
  }

  let text = explanationText.trim();
  let disclaimer = "";
  const discMatch = text.match(/Note:\s*(.+)$/i);
  if (discMatch) {
    disclaimer = discMatch[1].trim();
    text = text.slice(0, discMatch.index).trim();
  }

  const sentences = text
    .split(/(?<=\.)\s+/)
    .map((s) => s.trim())
    .filter(Boolean);
  const summary = sentences[0] || "";
  const remainder = sentences.slice(1).join(" ");

  const supporting = [];
  const opposing = [];

  const supMatch = remainder.match(
    /Top features shifting the prediction toward this class:\s*(.+?)(?=\s+Counteracting features|$)/i
  );
  if (supMatch) {
    supMatch[1]
      .split(";")
      .map((item) => item.trim().replace(/\.$/, ""))
      .filter(Boolean)
      .forEach((item) => supporting.push(item));
  }

  const oppMatch = remainder.match(
    /Counteracting features shifting confidence away from this class:\s*(.+)$/i
  );
  if (oppMatch) {
    oppMatch[1]
      .split(";")
      .map((item) => item.trim().replace(/\.$/, ""))
      .filter(Boolean)
      .forEach((item) => opposing.push(item));
  }

  return { summary, supporting, opposing, disclaimer };
}
