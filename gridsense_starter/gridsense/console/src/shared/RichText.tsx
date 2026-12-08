import { Fragment, type ReactNode } from "react";

/**
 * Lightweight, XSS-safe Markdown renderer for LLM / assistant replies.
 * Renders paragraphs, headings, bullet/numbered lists, **bold**, *italic*, and `code`
 * using React elements only (never dangerouslySetInnerHTML).
 */
function renderInline(line: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(\*\*([^*]+)\*\*|`([^`]+)`|\*([^*]+)\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;

  while ((match = pattern.exec(line)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(line.slice(lastIndex, match.index));
    }
    if (match[2] !== undefined) {
      nodes.push(<strong key={key++}>{match[2]}</strong>);
    } else if (match[3] !== undefined) {
      nodes.push(<code key={key++}>{match[3]}</code>);
    } else if (match[4] !== undefined) {
      nodes.push(<em key={key++}>{match[4]}</em>);
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < line.length) {
    // Strip trailing unclosed "**" if an LLM response was truncated mid-token
    nodes.push(line.slice(lastIndex).replace(/\*\*\s*$/, ""));
  }
  return nodes;
}

export function RichText({ text, className }: { text: string; className?: string }) {
  const lines = text.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let listItems: string[] = [];
  let listType: "ul" | "ol" | null = null;
  let blockKey = 0;

  function flushList() {
    if (!listItems.length || !listType) return;
    const Tag = listType;
    blocks.push(
      <Tag key={blockKey++} style={{ margin: "0.35rem 0", paddingLeft: "1.25rem" }}>
        {listItems.map((item, idx) => (
          <li key={idx}>{renderInline(item)}</li>
        ))}
      </Tag>,
    );
    listItems = [];
    listType = null;
  }

  for (const rawLine of lines) {
    const trimmed = rawLine.trim();
    if (!trimmed) {
      flushList();
      continue;
    }

    const bulletMatch = /^(?:[-*•])\s+(.*)$/.exec(trimmed);
    if (bulletMatch) {
      if (listType && listType !== "ul") flushList();
      listType = "ul";
      listItems.push(bulletMatch[1]);
      continue;
    }

    const orderedMatch = /^\d+\.\s+(.*)$/.exec(trimmed);
    if (orderedMatch) {
      if (listType && listType !== "ol") flushList();
      listType = "ol";
      listItems.push(orderedMatch[1]);
      continue;
    }

    flushList();

    const headingMatch = /^#{1,3}\s+(.*)$/.exec(trimmed);
    if (headingMatch) {
      blocks.push(
        <p key={blockKey++} style={{ margin: "0.4rem 0 0.2rem", fontWeight: 700 }}>
          {renderInline(headingMatch[1])}
        </p>,
      );
      continue;
    }

    blocks.push(
      <p key={blockKey++} style={{ margin: "0.25rem 0" }}>
        <Fragment>{renderInline(trimmed)}</Fragment>
      </p>,
    );
  }
  flushList();

  return <div className={className}>{blocks}</div>;
}
