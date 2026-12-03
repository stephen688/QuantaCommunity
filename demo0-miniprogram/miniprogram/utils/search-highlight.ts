export interface SearchTextFragment {
  text: string;
  highlighted: boolean;
}

const DISPLAY_TAG_PATTERN = /<!--[\s\S]*?-->|<\/?(?:em|strong|b|i|u|s|span|div|p|br|img|a|ul|ol|li|pre|code|h[1-6]|script|style|iframe|table|thead|tbody|tr|td|th)\b[^>]*>/gi;
const ENTITY_PATTERN = /&(#x[\da-f]+|#\d+|amp|lt|gt|quot|apos|nbsp);/gi;

/**
 * Converts search-result markup into escaped text fragments for native WXML.
 * Only <em> boundaries are treated as highlighting. Known HTML display tags
 * are removed; generic types and other literal angle brackets stay native text.
 */
export function parseSearchHighlight(
  value: unknown,
  keyword?: unknown,
  maxLength?: number,
): SearchTextFragment[] {
  const source = typeof value === 'string' ? value : value === undefined || value === null ? '' : String(value);
  if (!source) {
    return [];
  }

  const parsed = parseDisplayFragments(source);
  const normalized = normalizeFragments(parsed.fragments);
  const withFallback = parsed.hasExplicitHighlight
    ? normalized
    : highlightKeyword(normalized, normalizeKeyword(keyword));
  return truncateFragments(withFallback, maxLength);
}

/** Alias for callers that prefer the more general text terminology. */
export function parseSearchText(
  value: unknown,
  keyword?: unknown,
  maxLength?: number,
): SearchTextFragment[] {
  return parseSearchHighlight(value, keyword, maxLength);
}

/** Returns plain display text with known HTML markup removed. */
export function stripSearchMarkup(value: unknown): string {
  return fragmentsToText(parseSearchHighlight(value));
}

/** Cleans and truncates search text after markup has been removed. */
export function truncateSearchText(value: unknown, maxLength: number): string {
  return fragmentsToText(parseSearchHighlight(value, undefined, maxLength));
}

export function fragmentsToText(fragments: SearchTextFragment[]): string {
  return fragments.map((fragment) => fragment.text).join('');
}

function parseDisplayFragments(source: string): {
  fragments: SearchTextFragment[];
  hasExplicitHighlight: boolean;
} {
  const fragments: SearchTextFragment[] = [];
  let offset = 0;
  let highlightDepth = 0;
  let hasExplicitHighlight = false;

  for (const match of source.matchAll(DISPLAY_TAG_PATTERN)) {
    const index = match.index ?? offset;
    appendFragment(fragments, source.slice(offset, index), highlightDepth > 0);
    const tag = match[0];
    if (/^<\/em\b/i.test(tag)) {
      highlightDepth = Math.max(0, highlightDepth - 1);
      hasExplicitHighlight = true;
    } else if (/^<em\b/i.test(tag)) {
      highlightDepth += 1;
      hasExplicitHighlight = true;
    }
    offset = index + tag.length;
  }
  appendFragment(fragments, source.slice(offset), highlightDepth > 0);
  return { fragments, hasExplicitHighlight };
}

function appendFragment(
  fragments: SearchTextFragment[],
  text: string,
  highlighted: boolean,
): void {
  if (!text) {
    return;
  }
  fragments.push({ text, highlighted });
}

function normalizeFragments(fragments: SearchTextFragment[]): SearchTextFragment[] {
  const normalized: SearchTextFragment[] = [];
  for (const fragment of fragments) {
    const text = decodeEntities(fragment.text).replace(/\s+/g, ' ');
    if (!text) {
      continue;
    }
    const previous = normalized[normalized.length - 1];
    if (previous && previous.highlighted === fragment.highlighted) {
      previous.text += text;
    } else {
      normalized.push({ text, highlighted: fragment.highlighted });
    }
  }
  if (normalized.length > 0) {
    normalized[0].text = normalized[0].text.trimStart();
    const last = normalized[normalized.length - 1];
    last.text = last.text.trimEnd();
  }
  return normalized.filter((fragment) => fragment.text.length > 0);
}

function normalizeKeyword(value: unknown): string {
  if (value === undefined || value === null) {
    return '';
  }
  return String(value).replace(/\s+/g, ' ').trim();
}

function highlightKeyword(
  fragments: SearchTextFragment[],
  keyword: string,
): SearchTextFragment[] {
  if (!keyword) {
    return fragments;
  }
  const pattern = new RegExp(escapeRegExp(keyword), 'gi');
  const highlighted: SearchTextFragment[] = [];
  for (const fragment of fragments) {
    if (fragment.highlighted) {
      appendFragment(highlighted, fragment.text, true);
      continue;
    }
    let offset = 0;
    for (const match of fragment.text.matchAll(pattern)) {
      const index = match.index ?? offset;
      appendFragment(highlighted, fragment.text.slice(offset, index), false);
      appendFragment(highlighted, match[0], true);
      offset = index + match[0].length;
    }
    appendFragment(highlighted, fragment.text.slice(offset), false);
  }
  return normalizeFragments(highlighted);
}

function truncateFragments(
  fragments: SearchTextFragment[],
  maxLength?: number,
): SearchTextFragment[] {
  if (maxLength === undefined || !Number.isFinite(maxLength)) {
    return fragments;
  }
  const limit = Math.max(0, Math.floor(maxLength));
  if (limit === 0) {
    return [];
  }

  let remaining = limit;
  const truncated: SearchTextFragment[] = [];
  for (const fragment of fragments) {
    if (remaining <= 0) {
      break;
    }
    if (fragment.text.length <= remaining) {
      appendFragment(truncated, fragment.text, fragment.highlighted);
      remaining -= fragment.text.length;
      continue;
    }
    appendFragment(truncated, fragment.text.slice(0, remaining), fragment.highlighted);
    appendFragment(truncated, '…', false);
    remaining = 0;
  }
  return normalizeFragments(truncated);
}

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function decodeEntities(value: string): string {
  return value.replace(ENTITY_PATTERN, (_match, entity: string) => {
    const lower = entity.toLowerCase();
    if (lower === 'amp') return '&';
    if (lower === 'lt') return '<';
    if (lower === 'gt') return '>';
    if (lower === 'quot') return '"';
    if (lower === 'apos') return "'";
    if (lower === 'nbsp') return ' ';
    const base = lower.startsWith('#x') ? 16 : 10;
    const digits = lower.startsWith('#x') ? lower.slice(2) : lower.slice(1);
    const codePoint = Number.parseInt(digits, base);
    if (!Number.isInteger(codePoint) || codePoint < 0 || codePoint > 0x10ffff) {
      return _match;
    }
    return String.fromCodePoint(codePoint);
  });
}
