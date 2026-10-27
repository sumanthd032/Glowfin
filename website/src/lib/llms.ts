// The docs in reading order, for llms.txt and llms-full.txt (https://llmstxt.org): the same
// sections and order as the sidebar.
import { getCollection, type CollectionEntry } from 'astro:content';

type Entry = CollectionEntry<'docs'>;

export const SECTIONS: [string, string][] = [
	['Getting started', 'docs/getting-started/'],
	['Tutorials', 'docs/tutorials/'],
	['How-to guides', 'docs/guides/'],
	['Concepts', 'docs/concepts/'],
	['Reference', 'docs/reference/'],
	['Project', 'docs/project/'],
];

const order = (entry: Entry) => entry.data.sidebar?.order ?? Number.MAX_SAFE_INTEGER;

/** The docs pages by section, the introduction first, each section in sidebar order. */
export async function docsBySection(): Promise<[string, Entry[]][]> {
	const entries = await getCollection('docs');
	const intro = entries.filter((e) => e.id === 'docs');
	return [
		['Introduction', intro],
		...SECTIONS.map(([label, prefix]): [string, Entry[]] => [
			label,
			entries
				.filter((e) => e.id.startsWith(prefix))
				.sort((a, b) => order(a) - order(b) || a.data.title.localeCompare(b.data.title)),
		]),
	];
}

/** The page's Markdown source, as /md/<id>.md serves it. */
export function markdownUrl(site: string, base: string, entry: Entry): string {
	return new URL(`${base}md/${entry.id}.md`, site).href;
}
