<script lang="ts">
  export let status = 'pending';
  export let label = '';
  const positive = ['eligible', 'verified', 'supported', 'published', 'valid', 'met', 'success'];
  const negative = ['ineligible', 'failed', 'rejected', 'invalid', 'not_met'];
  const review = ['needs_review', 'conflict', 'unsupported_policy', 'unsupported', 'impact_pending', 'pending_extraction', 'pending', 'missing_evidence'];
  $: tone = positive.includes(status) ? 'positive' : negative.includes(status) ? 'negative' : review.includes(status) ? 'review' : 'neutral';
  $: text = label || status.replaceAll('_', ' ');
</script>
<span class="badge {tone}">{text}</span>
<style>
  .badge { display: inline-flex; align-items: center; width: fit-content; border: 1px solid transparent; border-radius: .4rem; padding: .23rem .55rem; font-size: .875rem; line-height: 1.4; font-weight: 600; text-transform: capitalize; white-space: nowrap; }
  .positive { background: var(--teal-soft); color: var(--teal); border-color: #ceeade; }
  .negative { background: var(--rose-soft); color: var(--rose); border-color: #f4d5df; }
  .review { background: var(--amber-soft); color: var(--amber); border-color: #f3e5c4; }
  .neutral { background: #edf2f9; color: #536981; border-color: #dfe7f2; }
</style>
