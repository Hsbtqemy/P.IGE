<script lang="ts">
	// Réglages: the agenda of P.IGE as a calendar address (ICS) to subscribe to in Thunderbird.
	import { v2 } from '../api2.js';
	import { failure } from './state.svelte.js';

	let url = $state<string | null | undefined>(undefined);
	let message = $state('');
	let info = $state('');
	let busy = $state(false);

	async function load() {
		try {
			url = (await v2.agendaFeed()).url;
		} catch (err) {
			message = failure(err, 'Adresse non chargée : ');
		}
	}

	$effect(() => {
		void load();
	});

	async function run(what: string, action: () => Promise<void>) {
		message = '';
		info = '';
		busy = true;
		try {
			await action();
		} catch (err) {
			message = failure(err, `${what} : `);
		} finally {
			busy = false;
		}
	}

	function create() {
		if (url && !confirm('Créer une nouvelle adresse ? L’actuelle cessera de fonctionner : il faudra la remplacer là où tu l’as ajoutée.')) return;
		void run('Adresse non créée', async () => {
			const had = !!url;
			url = (await v2.newAgendaFeed()).url;
			info = had ? 'Nouvelle adresse créée ; l’ancienne ne fonctionne plus.' : 'Adresse créée.';
		});
	}

	function stop() {
		if (!confirm('Désactiver l’adresse ? Les agendas abonnés ne recevront plus les événements de P.IGE.')) return;
		void run('Adresse non désactivée', async () => {
			await v2.stopAgendaFeed();
			url = null;
			info = 'Adresse désactivée.';
		});
	}

	function copy() {
		if (!url) return;
		void run('Copie impossible', async () => {
			await navigator.clipboard.writeText(url!);
			info = 'Adresse copiée.';
		});
	}
</script>

<section aria-labelledby="feed-title">
	<h2 id="feed-title">L’agenda de P.IGE dans Thunderbird</h2>
	<p class="hint">
		Les événements ajoutés dans l’Agenda (et ce qui est noté à l’avance pour un jour) forment un calendrier que Thunderbird,
		ou un téléphone, peut suivre : dans Thunderbird, <i>Nouvel agenda › Sur le réseau</i>, puis colle l’adresse. Il est en
		lecture seule : on modifie dans P.IGE et Thunderbird le relit de lui-même. Seuls le titre, l’heure, le projet et
		« annulé » y figurent, jamais le texte des notes.
	</p>
	<p class="hint">Qui a l’adresse voit ces événements : garde-la pour toi, et crée-en une nouvelle en cas de doute.</p>
	{#if message}<p class="warn" role="alert">{message}</p>{/if}
	{#if info}<p class="info" role="status">{info}</p>{/if}
	{#if url === undefined}
		<p class="muted">Chargement…</p>
	{:else if url}
		<div class="row">
			<input class="url" readonly value={url} aria-label="Adresse de l’agenda de P.IGE"
				onfocus={(e) => (e.currentTarget as HTMLInputElement).select()} />
			<button class="btn primary" onclick={copy} disabled={busy}>Copier</button>
		</div>
		<div class="row">
			<button class="btn" onclick={create} disabled={busy}>Nouvelle adresse</button>
			<button class="btn danger" onclick={stop} disabled={busy}>Désactiver</button>
		</div>
	{:else}
		<button class="btn" onclick={create} disabled={busy}>Créer l’adresse</button>
	{/if}
</section>

<style>
	section {
		display: flex;
		flex-direction: column;
		gap: 10px;
	}
	section > .btn {
		align-self: flex-start;
	}
	h2 {
		font-size: 1.25rem;
		margin: 0;
		padding-bottom: 4px;
		border-bottom: var(--rule);
	}
	.hint,
	.muted {
		margin: 0;
		font-size: 0.875rem;
		color: var(--muted);
		max-width: 64ch;
	}
	.warn {
		margin: 0;
		padding: 8px 12px;
		color: var(--warn);
		background: var(--warn-soft);
		border-radius: 8px;
	}
	.info {
		margin: 0;
		padding: 8px 12px;
		background: var(--soft);
		border-radius: 8px;
	}
	.row {
		display: flex;
		flex-wrap: wrap;
		gap: 6px;
	}
	.url {
		flex: 1 1 280px;
		min-width: 0;
		font: inherit;
		font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
		font-size: 0.8125rem;
		color: var(--ink);
		background: var(--surface);
		border: 1px solid var(--line);
		border-radius: 6px;
		padding: 6px 10px;
	}
	.danger {
		color: var(--warn);
	}
</style>
