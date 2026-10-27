// Each docs page's Markdown source, for "Copy page as Markdown" and for tools that read docs.
import type { APIRoute, GetStaticPaths } from 'astro';
import { getCollection, type CollectionEntry } from 'astro:content';

export const getStaticPaths: GetStaticPaths = async () =>
	(await getCollection('docs'))
		.filter((entry) => entry.id !== '404') // the not-found page has nothing to read
		.map((entry) => ({ params: { slug: entry.id }, props: { entry } }));

export const GET: APIRoute = ({ props }) => {
	const { entry } = props as { entry: CollectionEntry<'docs'> };
	const text = `# ${entry.data.title}\n\n${(entry.body ?? '').trim()}\n`;
	return new Response(text, { headers: { 'Content-Type': 'text/markdown; charset=utf-8' } });
};
