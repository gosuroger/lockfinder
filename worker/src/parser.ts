import { ApiError } from "./types";
import { validVisitsPath } from "./upstream";

const error = () => new ApiError("PARSER_ERROR", 502, "Nie rozpoznano struktury strony Lockme.");

export async function parseProfile(html: string, userId: number) {
  let name = "";
  let visitsPath: string | null = null;
  let avatar: string | null = null;
  await new HTMLRewriter()
    .on("h1", { text(chunk) { name += chunk.text; } })
    .on("section.profile_head section.basic img[src]", { element(element) {
      const src = element.getAttribute("src");
      if (!src || avatar) return;
      try {
        const url = new URL(src, "https://lock.me");
        if (url.protocol === "https:" && (url.hostname === "lock.me" || url.hostname === "static.lock.me")) avatar = url.href;
      } catch { /* Invalid image URL remains unknown. */ }
    } })
    .on("a.subpage_link[href]", { element(element) {
      const href = element.getAttribute("href");
      if (href && validVisitsPath(href, userId)) visitsPath = href;
    } })
    .transform(new Response(html)).arrayBuffer();
  name = name.replace(/\s+/g, " ").trim();
  if (!name || !visitsPath) throw error();
  const profilePath = (visitsPath as string).replace(/\/visits\/?$/, "");
  const countMatch = html.match(/Odwiedzone pokoje:\s*<\/strong>\s*(?:<[^>]+>\s*)*([\d\s\u00a0]+)/i);
  const count = countMatch ? Number(countMatch[1].replace(/\s/g, "")) : null;
  return {
    id: userId, name, avatar,
    profileUrl: `https://lock.me${profilePath}`,
    visitsUrl: `https://lock.me${visitsPath}`,
    declaredRoomsCount: count !== null && Number.isSafeInteger(count) ? count : null,
    visitsPath: visitsPath as string,
  };
}

function decode(text: string): string {
  const entities: Record<string, string> = { amp: "&", quot: '"', apos: "'", lt: "<", gt: ">", nbsp: " " };
  return text.replace(/&(#x[0-9a-f]+|#\d+|amp|quot|apos|lt|gt|nbsp);/gi, (whole, entity: string) => {
    if (entity[0] !== "#") return entities[entity.toLowerCase()] ?? whole;
    const n = entity[1].toLowerCase() === "x" ? parseInt(entity.slice(2), 16) : parseInt(entity.slice(1), 10);
    return n > 0 && n <= 0x10ffff && !(n >= 0xd800 && n <= 0xdfff) ? String.fromCodePoint(n) : whole;
  });
}

function attr(tag: string, name: string): string | null {
  const found = tag.match(new RegExp(`\\b${name}="([^"]*)"`, "i"));
  return found ? decode(found[1]) : null;
}

function text(value: string | undefined): string | null {
  return value ? decode(value.replace(/<[^>]*>/g, "")).replace(/\s+/g, " ").trim() || null : null;
}

function timelineContents(html: string): string {
  const opening = /<ul\b[^>]*class="[^"]*\bvisit_timeline\b[^"]*"[^>]*>/g;
  const match = opening.exec(html);
  if (!match) throw error();
  const tags = /<\/?ul\b[^>]*>/g;
  tags.lastIndex = opening.lastIndex;
  let depth = 1;
  for (let tag = tags.exec(html); tag; tag = tags.exec(html)) {
    depth += tag[0].startsWith("</") ? -1 : 1;
    if (depth === 0) return html.slice(opening.lastIndex, tag.index);
  }
  throw error();
}

export function parseHistory(html: string, userId: number, expectedTotal: number | null) {
  const component = html.match(/<[^>]+\bdata-live-name-value="User:Visit:History"[^>]*>/);
  if (!component) throw error();
  let props: Record<string, unknown>;
  try {
    const raw = attr(component[0], "data-live-props-value");
    const parsed: unknown = JSON.parse(raw ?? "");
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) throw error();
    props = parsed as Record<string, unknown>;
  } catch { throw error(); }
  if (props.user !== userId || props.year !== null || props.month !== null || props.q !== "" ||
      !Number.isSafeInteger(props.page) || (props.page as number) < 1 ||
      typeof props["@checksum"] !== "string" || !props["@checksum"]) throw error();
  const hasMore = /data-live-action-param="loadMore"/.test(html);
  let total = expectedTotal;
  if (total === null) {
    const timeline = timelineContents(html);
    const summaries = [...timeline.matchAll(/<summary\b[^>]*class="[^"]*\byear_number\b[^"]*"[^>]*>/g)];
    const counts = [...timeline.matchAll(/<summary\b[^>]*class="[^"]*\byear_number\b[^"]*"[^>]*>[\s\S]*?<strong>\s*(\d{4})\s*<\/strong>\s*\((\d+)\)[\s\S]*?<\/summary>/g)];
    if (summaries.length !== counts.length) throw error();
    const years = counts.map(c => c[1]);
    if (new Set(years).size !== years.length) throw error();
    total = counts.reduce((sum, item) => sum + Number(item[2]), 0);
    if (!Number.isSafeInteger(total)) throw error();
  }
  const tags = [...html.matchAll(/<article\b[^>]*\bdata-visit-year="[^"]*"[^>]*>/g)];
  if ([...html.matchAll(/<article\b[^>]*\bdata-visit-year\b/gi)].length !== tags.length) throw error();
  const visits = tags.map(tag => {
    const id = attr(tag[0], "id");
    if (!id || !/^userVisit-[0-9A-HJKMNP-TV-Z]{26}$/.test(id)) throw error();
    const end = html.indexOf("</header>", tag.index);
    const next = html.indexOf("</article>", tag.index);
    if (end < 0 || next < 0 || end > next) throw error();
    const header = html.slice(tag.index, end);
    const anchor = header.match(/<a\b(?=[^>]*\bclass="[^"]*\bname\b[^"]*")[^>]*>[\s\S]*?<\/a>/);
    const anchorTag = anchor?.[0].match(/^<a\b[^>]*>/)?.[0];
    const href = anchorTag ? attr(anchorTag, "href") : null;
    let roomUrl: string | null = null;
    let roomId: number | null = null;
    if (href) {
      try {
        const url = new URL(href, "https://lock.me");
        if (url.protocol === "https:") {
          roomUrl = url.href;
          const match = url.hostname === "lock.me" && url.pathname.match(/\/escape-room\/[^/]+\/(\d+)-[^/]+\/?$/);
          if (match) {
            const parsed = Number(match[1]);
            if (Number.isSafeInteger(parsed) && parsed > 0) roomId = parsed;
          }
        }
      } catch { throw error(); }
    }
    const where = text(header.match(/<small\b[^>]*class="[^"]*\broom_where\b[^"]*"[^>]*>([\s\S]*?)<\/small>/)?.[1]);
    const locationParts = where?.split(",").map(part => part.trim());
    const company = locationParts?.length === 2 ? locationParts[0] || null : null;
    const city = locationParts?.length === 2 ? locationParts[1] || null : null;
    const date = text(header.match(/<time\b[^>]*>([\s\S]*?)<\/time>/)?.[1]);
    const dateMatch = date?.match(/^(\d{1,2})\.(\d{1,2})\.(\d{4})$/);
    const isoDate = dateMatch ? `${dateMatch[3]}-${dateMatch[2].padStart(2, "0")}-${dateMatch[1].padStart(2, "0")}` : null;
    const parsedDate = isoDate ? new Date(`${isoDate}T00:00:00Z`) : null;
    const visitedAt = parsedDate && !Number.isNaN(parsedDate.getTime()) && parsedDate.toISOString().slice(0, 10) === isoDate ? isoDate : null;
    return {
      visitId: id, roomId, roomName: text(anchor?.[0]), company, city,
      roomUrl, visitedAt, locationText: where,
    };
  });
  if (new Set(visits.map(v => v.visitId)).size !== visits.length || visits.length > total) throw error();
  const complete = !hasMore && visits.length === total;
  return { visits, total, complete, hasMore, props };
}
