<template>
  <template v-for="(piece,index) in pieces" :key="index"><mark v-if="piece.hit">{{ piece.value }}</mark><template v-else>{{ piece.value }}</template></template>
</template>

<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{ text?: string; marked?: string }>()
// Compatibility with the existing search API. Only exact, balanced <mark>
// delimiters carry meaning. Render all returned data through Vue text nodes.
const pieces = computed(() => {
  const source = props.marked || ''
  const plain = [{ value: props.text ?? source, hit: false }]
  if (!source || source === props.text) return plain
  const segments: { value: string; hit: boolean }[] = []
  let hit = false
  for (const value of source.split(/(<\/?mark>)/)) {
    if (value === '<mark>' || value === '</mark>') {
      if (hit === (value === '<mark>')) return plain
      hit = !hit
    } else if (value) {
      segments.push({value, hit})
    }
  }
  if (hit) return plain
  // A stale highlight must never replace the actual title or technical name.
  if (props.text != null && segments.map(s=>s.value).join('') !== props.text) return plain
  return segments
})
</script>
