<script lang="ts">
  import type { DiffParts } from '$lib/api/localData';
  export let text: string;
  export let parts: DiffParts | undefined = undefined;
  export let removed = false;
</script>

{#if parts}{#each parts as part}{#if part.changed}{#if removed}<del>{part.text}</del>{:else}<ins>{part.text}</ins>{/if}{:else}{part.text}{/if}{/each}{:else}{text}{/if}

<style>
  del { background: #fbe2de; color: #76291e; text-decoration: line-through; }
  ins { background: #d8efd9; color: #164b2b; text-decoration: underline; }
</style>
