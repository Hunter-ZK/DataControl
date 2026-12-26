<template>
  <span class="diff-text"><template v-for="(run, index) in runs" :key="index"><template v-if="!run.changed">{{ run.text }}</template><ins v-else-if="addition">{{ run.text }}</ins><del v-else>{{ run.text }}</del></template></span>
</template>
<script setup lang="ts">
import type { DiffRun } from './textDiff'
defineProps<{ runs: DiffRun[]; addition?: boolean }>()
</script>
<style scoped>
.diff-text{white-space:pre-wrap;overflow-wrap:anywhere}
ins,del{padding:1px 0;border-radius:3px}
ins{background:#d1f6e9;color:#045e4d;text-decoration:underline;text-underline-offset:3px}
del{background:#ffe5e5;color:#952b2b}
</style>
