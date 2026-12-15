/**
 * Copyright (c) 2023-present Plane Software, Inc. and contributors
 * SPDX-License-Identifier: AGPL-3.0-only
 * See the LICENSE file for details.
 */

import type { TJqlField } from "@/services/jql.service";

export type PresetFilter = {
  id: string;
  name: string;
  jql: string;
  description: string;
};

export const PRESET_FILTERS: PresetFilter[] = [
  {
    id: "preset-my-open",
    name: "My open work items",
    jql: "assignee = currentUser() AND resolution = Unresolved ORDER BY updated DESC",
    description: "Unresolved work items assigned to you",
  },
  {
    id: "preset-reported",
    name: "Reported by me",
    jql: "reporter = currentUser() ORDER BY updated DESC",
    description: "Work items you reported",
  },
  {
    id: "preset-recent",
    name: "Recently updated",
    jql: "updated >= -7d ORDER BY updated DESC",
    description: "Updated in the last 7 days",
  },
  {
    id: "preset-done",
    name: "Done recently",
    jql: 'statusCategory = "Done" AND updated >= -7d ORDER BY updated DESC',
    description: "Completed in the last 7 days",
  },
  {
    id: "preset-all",
    name: "All work items",
    jql: "ORDER BY updated DESC",
    description: "Every work item in projects you belong to",
  },
];

export const DEFAULT_JQL = PRESET_FILTERS[0].jql;

export type BasicFiltersState = {
  project: string;
  type: string;
  status: string;
  assignee: string;
  text: string;
};

export const EMPTY_BASIC: BasicFiltersState = {
  project: "",
  type: "",
  status: "",
  assignee: "",
  text: "",
};

/** Quote a JQL value if it contains spaces, quotes, or operator characters. */
export function quoteJqlValue(value: string): string {
  const trimmed = value.trim();
  if (!trimmed) return '""';
  if (/^[A-Za-z0-9_.\-@]+$/.test(trimmed) && !/^(AND|OR|NOT|IN|IS|ORDER|BY|ASC|DESC|EMPTY|NULL)$/i.test(trimmed)) {
    return trimmed;
  }
  return `"${trimmed.replace(/\\/g, "\\\\").replace(/"/g, '\\"')}"`;
}

export function buildJqlFromBasic(
  basic: BasicFiltersState,
  orderBy?: { field: string; direction: "ASC" | "DESC" } | null
): string {
  const clauses: string[] = [];
  if (basic.project) clauses.push(`project = ${quoteJqlValue(basic.project)}`);
  if (basic.type) clauses.push(`type = ${quoteJqlValue(basic.type)}`);
  if (basic.status) clauses.push(`status = ${quoteJqlValue(basic.status)}`);
  if (basic.assignee) {
    clauses.push(
      basic.assignee === "currentUser()"
        ? "assignee = currentUser()"
        : basic.assignee === "EMPTY"
          ? "assignee IS EMPTY"
          : `assignee = ${quoteJqlValue(basic.assignee)}`
    );
  }
  if (basic.text.trim()) {
    clauses.push(`text ~ ${quoteJqlValue(basic.text.trim())}`);
  }
  const where = clauses.join(" AND ");
  const sort = orderBy ? `ORDER BY ${orderBy.field} ${orderBy.direction}` : "ORDER BY updated DESC";
  return where ? `${where} ${sort}` : sort;
}

/** Extract the primary ORDER BY clause from a JQL query (if any). */
/** The query without its ORDER BY clause, whitespace squeezed and lower-cased, for comparing queries. */
export function normalizeJqlFilterPart(jql: string): string {
  return jql
    .replace(/\border\s+by\b[\s\S]*$/i, "")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

export function parseOrderBy(jql: string): { field: string; direction: "ASC" | "DESC" } | null {
  const match = /\bORDER\s+BY\s+("[^"]+"|'[^']+'|[A-Za-z0-9_]+)(?:\s+(ASC|DESC))?/i.exec(jql);
  if (!match) return null;
  const rawField = match[1].replace(/^["']|["']$/g, "");
  const dir = (match[2]?.toUpperCase() === "ASC" ? "ASC" : match[2]?.toUpperCase() === "DESC" ? "DESC" : "ASC") as
    | "ASC"
    | "DESC";
  return { field: rawField, direction: dir };
}

/** Replace or append ORDER BY in a JQL string. */
export function rewriteOrderBy(jql: string, field: string, direction: "ASC" | "DESC"): string {
  const formattedField = /\s/.test(field) ? `"${field}"` : field;
  const orderClause = `ORDER BY ${formattedField} ${direction}`;
  const idx = findOrderByIndex(jql);
  const head = (idx >= 0 ? jql.slice(0, idx) : jql).trim();
  return head ? `${head} ${orderClause}` : orderClause;
}

function findOrderByIndex(jql: string): number {
  let inQuote: string | null = null;
  for (let i = 0; i < jql.length; i++) {
    const ch = jql[i];
    if (inQuote) {
      if (ch === "\\" && i + 1 < jql.length) {
        i++;
      } else if (ch === inQuote) {
        inQuote = null;
      }
      continue;
    }
    if (ch === '"' || ch === "'") {
      inQuote = ch;
      continue;
    }
    if (jql.slice(i).match(/^order\s+by\b/i) && (i === 0 || /\s|\)/.test(jql[i - 1]))) {
      return i;
    }
  }
  return -1;
}

/** Best-effort parse of simple AND-only JQL back into Basic dropdowns; returns null if complex. */
export function tryParseBasicFromJql(jql: string): BasicFiltersState | null {
  const idx = findOrderByIndex(jql);
  const body = (idx >= 0 ? jql.slice(0, idx) : jql).trim();
  if (!body) return { ...EMPTY_BASIC };
  if (/[()]/.test(body.replace(/currentUser\(\)/gi, ""))) return null;
  if (/\b(OR|NOT)\b/i.test(body.replace(/\bIS\s+NOT\s+EMPTY\b/gi, ""))) return null;

  const result: BasicFiltersState = { ...EMPTY_BASIC };
  const parts = body.split(/\s+AND\s+/i);
  for (const part of parts) {
    const m = /^([A-Za-z]+)\s*(=|~|IS)\s*(.+)$/i.exec(part.trim());
    if (!m) return null;
    const field = m[1].toLowerCase();
    const op = m[2].toUpperCase();
    let val = m[3].trim();
    if ((val.startsWith('"') && val.endsWith('"')) || (val.startsWith("'") && val.endsWith("'"))) {
      val = val.slice(1, -1).replace(/\\(.)/g, "$1");
    }
    if (field === "project" && op === "=") result.project = val;
    else if ((field === "type" || field === "issuetype") && op === "=") result.type = val;
    else if (field === "status" && op === "=") result.status = val;
    else if (field === "assignee" && op === "IS" && /^EMPTY$/i.test(val)) result.assignee = "EMPTY";
    else if (field === "assignee" && op === "=") result.assignee = val;
    else if (field === "text" && op === "~") result.text = val;
    else return null;
  }
  return result;
}

export type HighlightToken = {
  text: string;
  kind: "plain" | "field" | "operator" | "keyword" | "function" | "string" | "number";
  start: number;
  end: number;
};

const KEYWORDS = new Set(["AND", "OR", "NOT", "IN", "IS", "ORDER", "BY", "ASC", "DESC", "EMPTY", "NULL"]);

export function tokenizeForHighlight(text: string, fieldNames: Set<string>): HighlightToken[] {
  const tokens: HighlightToken[] = [];
  const n = text.length;
  let i = 0;

  while (i < n) {
    const ch = text[i];
    if (/\s/.test(ch)) {
      const start = i;
      while (i < n && /\s/.test(text[i])) i++;
      tokens.push({ text: text.slice(start, i), kind: "plain", start, end: i });
      continue;
    }

    if (ch === '"' || ch === "'") {
      const start = i;
      const q = ch;
      i++;
      while (i < n) {
        if (text[i] === "\\" && i + 1 < n) {
          i += 2;
        } else if (text[i] === q) {
          i++;
          break;
        } else {
          i++;
        }
      }
      const raw = text.slice(start, i);
      const inner = raw.slice(1, raw.endsWith(q) && raw.length >= 2 ? -1 : undefined).toLowerCase();
      const kind = fieldNames.has(inner) ? "field" : "string";
      tokens.push({ text: raw, kind, start, end: i });
      continue;
    }

    if (ch === "(" || ch === ")" || ch === ",") {
      tokens.push({ text: ch, kind: "plain", start: i, end: i + 1 });
      i++;
      continue;
    }

    const two = text.slice(i, i + 2);
    if (two === "!=" || two === "!~" || two === ">=" || two === "<=") {
      tokens.push({ text: two, kind: "operator", start: i, end: i + 2 });
      i += 2;
      continue;
    }

    if (ch === "=" || ch === "~" || ch === ">" || ch === "<" || ch === "!") {
      tokens.push({ text: ch, kind: "operator", start: i, end: i + 1 });
      i++;
      continue;
    }

    const start = i;
    while (i < n && !/[\s(),=~<>!"']/.test(text[i])) i++;
    const word = text.slice(start, i);
    const upper = word.toUpperCase();
    let kind: HighlightToken["kind"] = "plain";
    if (text[i] === "(") {
      kind = "function";
    } else if (upper === "IN" || upper === "IS") {
      kind = "operator";
    } else if (KEYWORDS.has(upper)) {
      kind = "keyword";
    } else if (fieldNames.has(word.toLowerCase())) {
      kind = "field";
    } else if (/^[+-]?\d+(?:\.\d+)?[mhdw]?$/i.test(word)) {
      kind = "number";
    }
    tokens.push({ text: word, kind, start, end: i });
  }
  return tokens;
}

export type CursorContext =
  | {
      kind: "field";
      prefix: string;
      replaceStart: number;
      replaceEnd: number;
      sortableOnly: boolean;
    }
  | {
      kind: "operator";
      field: TJqlField;
      prefix: string;
      replaceStart: number;
      replaceEnd: number;
    }
  | {
      kind: "value";
      field: TJqlField;
      prefix: string;
      replaceStart: number;
      replaceEnd: number;
      quoteWrap: boolean;
    }
  | {
      kind: "keyword";
      prefix: string;
      replaceStart: number;
      replaceEnd: number;
      inOrderBy: boolean;
    };

/** Determine what autocomplete should offer at the current cursor offset. */
export function analyzeCursorContext(text: string, cursor: number, fields: TJqlField[]): CursorContext {
  const before = text.slice(0, cursor);
  const fieldLookup = new Map<string, TJqlField>();
  for (const f of fields) {
    fieldLookup.set(f.name.toLowerCase(), f);
    for (const a of f.aliases) fieldLookup.set(a.toLowerCase(), f);
  }

  // Detect if we are currently inside an unfinished quoted token
  let quoteChar: string | null = null;
  let quoteStart = -1;
  for (let i = 0; i < before.length; i++) {
    const ch = before[i];
    if (quoteChar) {
      if (ch === "\\" && i + 1 < before.length) i++;
      else if (ch === quoteChar) {
        quoteChar = null;
        quoteStart = -1;
      }
    } else if (ch === '"' || ch === "'") {
      quoteChar = ch;
      quoteStart = i;
    }
  }

  const tokenMatch = /([^\s(),=~<>!]+)$/.exec(before);
  const partial = quoteChar ? before.slice(quoteStart + 1) : tokenMatch ? tokenMatch[1] : "";
  const replaceStart = quoteChar ? quoteStart : tokenMatch ? cursor - partial.length : cursor;
  const prefixBeforePartial = before.slice(0, replaceStart).trimEnd();

  // Check if inside ORDER BY
  const orderIdx = findOrderByIndex(prefixBeforePartial + " ");
  if (orderIdx >= 0) {
    const afterOrder = prefixBeforePartial.slice(orderIdx).replace(/^order\s+by\s*/i, "");
    if (!afterOrder || afterOrder.endsWith(",")) {
      return {
        kind: "field",
        prefix: partial,
        replaceStart,
        replaceEnd: cursor,
        sortableOnly: true,
      };
    }
    const lastWord = afterOrder.split(/[\s,]+/).pop() ?? "";
    if (fieldLookup.has(lastWord.replace(/^["']|["']$/g, "").toLowerCase())) {
      return {
        kind: "keyword",
        prefix: partial,
        replaceStart,
        replaceEnd: cursor,
        inOrderBy: true,
      };
    }
    return {
      kind: "keyword",
      prefix: partial,
      replaceStart,
      replaceEnd: cursor,
      inOrderBy: true,
    };
  }

  // Check if inside IN (...) list
  const openParenIdx = prefixBeforePartial.lastIndexOf("(");
  const closeParenIdx = prefixBeforePartial.lastIndexOf(")");
  if (openParenIdx > closeParenIdx) {
    const beforeParen = prefixBeforePartial.slice(0, openParenIdx).trimEnd();
    const inMatch = /("[^"]+"|'[^']+'|[A-Za-z0-9_]+)\s+(?:NOT\s+)?IN$/i.exec(beforeParen);
    if (inMatch) {
      const f = fieldLookup.get(inMatch[1].replace(/^["']|["']$/g, "").toLowerCase());
      if (f) {
        return {
          kind: "value",
          field: f,
          prefix: partial,
          replaceStart,
          replaceEnd: cursor,
          quoteWrap: true,
        };
      }
    }
  }

  // Empty or after AND / OR / NOT / ( -> field
  if (!prefixBeforePartial || /(?:\b(?:AND|OR|NOT)|\()\s*$/i.test(prefixBeforePartial)) {
    return {
      kind: "field",
      prefix: partial,
      replaceStart,
      replaceEnd: cursor,
      sortableOnly: false,
    };
  }

  // Right after `<field> <op>` -> value
  const opMatch = /("[^"]+"|'[^']+'|[A-Za-z0-9_]+)\s*(=|!=|~|!~|>=|<=|>|<|\bIN|\bNOT\s+IN)$/i.exec(prefixBeforePartial);
  if (opMatch) {
    const f = fieldLookup.get(opMatch[1].replace(/^["']|["']$/g, "").toLowerCase());
    if (f) {
      return {
        kind: "value",
        field: f,
        prefix: partial,
        replaceStart,
        replaceEnd: cursor,
        quoteWrap: true,
      };
    }
  }

  // Right after `<field>` -> operator
  const fieldMatch = /(?:^|[\s(])("[^"]+"|'[^']+'|[A-Za-z0-9_]+)$/.exec(prefixBeforePartial);
  if (fieldMatch) {
    const f = fieldLookup.get(fieldMatch[1].replace(/^["']|["']$/g, "").toLowerCase());
    if (f) {
      return {
        kind: "operator",
        field: f,
        prefix: partial,
        replaceStart,
        replaceEnd: cursor,
      };
    }
  }

  return {
    kind: "keyword",
    prefix: partial,
    replaceStart,
    replaceEnd: cursor,
    inOrderBy: false,
  };
}
