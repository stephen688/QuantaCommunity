export type AiSummaryBlock = {
  kind: 'heading' | 'paragraph';
  text: string;
};

function cleanInlineMarkdown(value: string): string {
  return value
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/`{1,3}/g, '')
    .replace(/\*\*([^*]+)\*\*/g, '$1')
    .replace(/~~([^~]+)~~/g, '$1')
    .replace(/\\([\\`*_{}\[\]()#+.!>\-])/g, '$1')
    .trim();
}

function extractHeading(line: string): string | null {
  const hashMatch = line.match(/^#{1,6}\s+(.+)$/);
  if (hashMatch) {
    return cleanInlineMarkdown(hashMatch[1]);
  }
  const emphasisMatch = line.match(/^\*\*(.+?)\*\*\s*:?[ \t]*$/);
  return emphasisMatch ? cleanInlineMarkdown(emphasisMatch[1]) : null;
}

function cleanParagraphLine(line: string): string {
  const withoutQuote = line.replace(/^>\s?/, '');
  const withoutListMarker = withoutQuote.replace(/^[-*+]\s+/, '');
  return cleanInlineMarkdown(withoutListMarker);
}

/** Convert existing AI Markdown/plain text into renderable headings and paragraphs. */
export function parseAiSummary(text: string): AiSummaryBlock[] {
  if (typeof text !== 'string' || !text.trim()) {
    return [];
  }

  const blocks: AiSummaryBlock[] = [];
  const paragraphLines: string[] = [];

  const flushParagraph = (): void => {
    const paragraph = paragraphLines.filter(Boolean).join('\n').trim();
    if (paragraph) {
      blocks.push({ kind: 'paragraph', text: paragraph });
    }
    paragraphLines.length = 0;
  };

  for (const rawLine of text.replace(/\r\n?/g, '\n').split('\n')) {
    const line = rawLine.trim();
    if (!line) {
      flushParagraph();
      continue;
    }

    const heading = extractHeading(line);
    if (heading) {
      flushParagraph();
      blocks.push({ kind: 'heading', text: heading });
      continue;
    }

    const paragraphLine = cleanParagraphLine(line);
    if (paragraphLine) {
      paragraphLines.push(paragraphLine);
    }
  }
  flushParagraph();

  return blocks;
}

/** Return the first three existing cleaned source lines for a compact card preview. */
export function getAiSummaryPreview(text: string): string {
  const lines = parseAiSummary(text).flatMap((block) => block.text.split('\n'));
  return lines.slice(0, 3).join('\n');
}
