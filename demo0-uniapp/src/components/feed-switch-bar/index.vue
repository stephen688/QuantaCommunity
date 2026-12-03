<template>
<view class="feed-switch-bar" aria-hidden="true">
  <view class="feed-switch-bar__fill" />
</view>
</template>

<script setup lang="ts">
import { migrationProps, useMigrationComponent } from '../../runtime/migration';
import definition from './index.controller';

const props = defineProps(migrationProps(definition));
const emit = defineEmits([]);

const {  } = useMigrationComponent(definition, props, (name, event) => (emit as (key: string, payload: unknown) => void)(name, event));
</script>

<style scoped>

</style>
