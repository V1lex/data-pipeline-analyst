export function splitMessageCode(message) {
  const parts = [];
  const pattern = /```(?:python|py|pyspark)[ \t]*\n([\s\S]*?)```/gi;
  let end = 0;
  for (const match of message.matchAll(pattern)) {
    if (match.index > end) parts.push({ type: 'text', value: message.slice(end, match.index) });
    parts.push({ type: 'code', value: match[1] });
    end = match.index + match[0].length;
  }
  if (end < message.length || !parts.length) parts.push({ type: 'text', value: message.slice(end) });
  return parts;
}
