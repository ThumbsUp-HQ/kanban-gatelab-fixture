export function sanitizeMarkdownPreview(rawHtml: string): string {
  if (!rawHtml) {
    return "";
  }
  let sanitized = rawHtml.replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, "");
  sanitized = sanitized.replace(/javascript:/gi, "");
  return sanitized.trim();
}
