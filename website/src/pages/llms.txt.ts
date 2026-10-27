// An index of the documentation for language models and the tools that feed them.
import type { APIRoute } from 'astro';
import { docsBySection, markdownUrl } from '../lib/llms';
import { SITE } from '../site.mjs';

export const GET: APIRoute = async () => {
	const base = import.meta.env.BASE_URL;
	const lines = [
		'# Glowfin',
		'',
		'> Glowfin answers questions about a code repository from the code checked out on your machine. Every sentence of an answer cites the file and lines it comes from, and each citation is checked before it is shown. It also finds documentation that has drifted from the code.',
		'',
		`The full documentation in one file: ${new URL(`${base}llms-full.txt`, SITE).href}`,
	];
	for (const [label, entries] of await docsBySection()) {
		lines.push('', `## ${label}`, '');
		for (const entry of entries) {
			const about = entry.data.description ? `: ${entry.data.description}` : '';
			lines.push(`- [${entry.data.title}](${markdownUrl(SITE, base, entry)})${about}`);
		}
	}
	return new Response(`${lines.join('\n')}\n`, {
		headers: { 'Content-Type': 'text/plain; charset=utf-8' },
	});
};
