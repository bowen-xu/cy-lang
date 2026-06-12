<template>
  <div class="hir-tree">
    <div class="hir-tree__toolbar">
      <ElInput
        v-model="filterText"
        size="small"
        clearable
        placeholder="过滤函数、变量、类型或关系"
      />
      <span>{{ nodeCount }} nodes</span>
    </div>

    <ElTree
      v-if="treeData.length"
      ref="treeRef"
      :data="treeData"
      :props="{ label: 'label', children: 'children' }"
      :default-expanded-keys="defaultExpandedKeys"
      :filter-node-method="filterNode"
      node-key="id"
      class="hir-tree__tree"
    >
      <template #default="{ data }">
        <div class="hir-tree__node">
          <div class="hir-tree__node-main">
            <ElTag size="small" effect="plain" class="hir-tree__kind">{{ data.kind }}</ElTag>
            <span class="hir-tree__label">{{ data.label }}</span>
          </div>
          <span v-if="data.detail" class="hir-tree__detail">{{ data.detail }}</span>
        </div>
      </template>
    </ElTree>
    <ElEmpty v-else description="当前 HIR snapshot 没有可展示的节点" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue';

import type { ProfilerEdge, ProfilerNode, ProfilerSnapshot } from '@/types/profiler';

interface HirTreeNode {
  id: string;
  label: string;
  kind: string;
  detail?: string;
  searchText: string;
  children?: HirTreeNode[];
}

const props = defineProps<{
  snapshot: ProfilerSnapshot;
}>();

const filterText = ref('');
const treeRef = ref<{ filter: (value: string) => void }>();

const treeData = computed<HirTreeNode[]>(() => {
  const moduleName = stringValue(props.snapshot.module?.name) || 'module';
  const modulePath = stringValue(props.snapshot.module?.path);
  const declarationNodes = props.snapshot.nodes
    .filter((node) => node.kind !== 'scope')
    .sort(compareByModuleOrder)
    .map((node) => declarationTreeNode(node));
  const scopeNodes = props.snapshot.nodes
    .filter((node) => node.kind === 'scope')
    .map((node) => scopeTreeNode(node, props.snapshot.edges));
  const relationNodes = props.snapshot.edges.map((edge, index) => relationTreeNode(edge, index));

  return [{
    id: 'hir-root',
    kind: 'module',
    label: moduleName,
    detail: compact([modulePath, props.snapshot.stage]).join(' · '),
    searchText: searchText(['module', moduleName, modulePath, props.snapshot.stage]),
    children: compactNodes([
      groupNode('hir-declarations', 'declarations', 'Declarations', `${declarationNodes.length}`, declarationNodes),
      groupNode('hir-scopes', 'scopes', 'Scopes', `${scopeNodes.length}`, scopeNodes),
      groupNode('hir-relations', 'relations', 'Relations', `${relationNodes.length}`, relationNodes)
    ])
  }];
});

const nodeCount = computed(() => props.snapshot.nodes.length);
const defaultExpandedKeys = computed(() => {
  return [
    'hir-root',
    'hir-declarations',
    'hir-scopes'
  ];
});

watch(filterText, async (value) => {
  await nextTick();
  treeRef.value?.filter(value);
});

function filterNode(value: string, data: unknown): boolean {
  if (!value.trim()) {
    return true;
  }
  if (!isRecord(data) || typeof data.searchText !== 'string') {
    return false;
  }
  return data.searchText.includes(value.trim().toLowerCase());
}

function declarationTreeNode(node: ProfilerNode): HirTreeNode {
  const name = stringValue(node.name) || node.id;
  const detail = declarationDetail(node);
  const children = compactNodes([
    paramsNode(node),
    scalarNode(`${node.id}:return`, 'return', 'Return type', node.return_type),
    scalarNode(`${node.id}:type`, 'type', 'Inferred type', node.type),
    scalarNode(`${node.id}:origin`, 'origin', 'Origin module', node.origin_module),
    listNode(`${node.id}:decorators`, 'decorators', 'Decorators', node.decorators),
    listNode(`${node.id}:generic_params`, 'generics', 'Generic params', node.generic_params)
  ]);

  return {
    id: node.id,
    kind: node.kind,
    label: name,
    detail,
    searchText: searchText([node.kind, name, detail, node.id, node.type, node.return_type, node.origin_module]),
    children
  };
}

function scopeTreeNode(node: ProfilerNode, edges: ProfilerEdge[]): HirTreeNode {
  const name = stringValue(node.name) || node.id;
  const symbols = Array.isArray(node.symbols) ? node.symbols : [];
  const overloads = isRecord(node.overloads) ? node.overloads : {};
  const overloadKinds = isRecord(node.overload_kinds) ? node.overload_kinds : {};
  const binds = edges.filter((edge) => edge.from === node.id && edge.kind === 'binds');
  const children = compactNodes([
    groupNode(
      `${node.id}:symbols`,
      'symbols',
      'Symbols',
      `${symbols.length}`,
      symbols.map((symbol, index) => {
        const label = String(symbol);
        const overloadCount = overloads[label];
        const overloadKind = overloadKinds[label];
        return {
          id: `${node.id}:symbol:${index}:${label}`,
          kind: 'symbol',
          label,
          detail: compact([formatValue(overloadKind), overloadCount === undefined ? '' : `${formatValue(overloadCount)} overloads`]).join(' · '),
          searchText: searchText(['symbol', label, overloadKind, overloadCount])
        };
      })
    ),
    groupNode(
      `${node.id}:binds`,
      'binds',
      'Bindings',
      `${binds.length}`,
      binds.map((edge, index) => relationTreeNode(edge, index, `${node.id}:bind`))
    )
  ]);

  return {
    id: node.id,
    kind: 'scope',
    label: name,
    detail: `${symbols.length} symbols`,
    searchText: searchText(['scope', name, node.id, ...symbols]),
    children
  };
}

function relationTreeNode(edge: ProfilerEdge, index: number, prefix = 'hir-edge'): HirTreeNode {
  const label = edge.label ? `${edge.label}` : `${edge.from} -> ${edge.to}`;
  const detail = `${edge.kind}: ${edge.from} -> ${edge.to}`;
  return {
    id: `${prefix}:${index}:${edge.kind}:${edge.from}:${edge.to}`,
    kind: edge.kind,
    label,
    detail,
    searchText: searchText([edge.kind, edge.label, edge.from, edge.to])
  };
}

function paramsNode(node: ProfilerNode): HirTreeNode | null {
  const params = Array.isArray(node.params) ? node.params : [];
  if (params.length === 0) {
    return null;
  }
  return groupNode(
    `${node.id}:params`,
    'params',
    'Parameters',
    `${params.length}`,
    params.map((param, index) => {
      const data = isRecord(param) ? param : {};
      const name = stringValue(data.name) || `param ${index + 1}`;
      const type = data.type;
      return {
        id: `${node.id}:param:${index}:${name}`,
        kind: 'param',
        label: name,
        detail: formatValue(type),
        searchText: searchText(['param', name, type])
      };
    })
  );
}

function scalarNode(id: string, kind: string, label: string, value: unknown): HirTreeNode | null {
  if (value === null || value === undefined || value === '') {
    return null;
  }
  const detail = formatValue(value);
  return {
    id,
    kind,
    label,
    detail,
    searchText: searchText([kind, label, detail])
  };
}

function listNode(id: string, kind: string, label: string, value: unknown): HirTreeNode | null {
  if (!Array.isArray(value) || value.length === 0) {
    return null;
  }
  return groupNode(
    id,
    kind,
    label,
    `${value.length}`,
    value.map((item, index) => ({
      id: `${id}:${index}`,
      kind: 'item',
      label: formatValue(item),
      searchText: searchText([kind, label, item])
    }))
  );
}

function groupNode(id: string, kind: string, label: string, detail: string, children: HirTreeNode[]): HirTreeNode | null {
  if (children.length === 0) {
    return null;
  }
  return {
    id,
    kind,
    label,
    detail,
    searchText: searchText([kind, label, detail, ...children.map((child) => child.searchText)]),
    children
  };
}

function declarationDetail(node: ProfilerNode): string {
  if (node.kind === 'function') {
    const params = Array.isArray(node.params)
      ? node.params.map((param) => {
          const data = isRecord(param) ? param : {};
          return `${stringValue(data.name)}: ${formatValue(data.type) || '?'}`;
        }).join(', ')
      : '';
    return `(${params}) -> ${formatValue(node.return_type) || '?'}`;
  }
  if (node.kind === 'var') {
    return formatValue(node.type);
  }
  return compact([formatValue(node.type), formatValue(node.origin_module)]).join(' · ');
}

function compareByModuleOrder(left: ProfilerNode, right: ProfilerNode): number {
  const leftOrder = typeof left.module_order === 'number' ? left.module_order : Number.MAX_SAFE_INTEGER;
  const rightOrder = typeof right.module_order === 'number' ? right.module_order : Number.MAX_SAFE_INTEGER;
  if (leftOrder !== rightOrder) {
    return leftOrder - rightOrder;
  }
  return String(left.name ?? left.id).localeCompare(String(right.name ?? right.id));
}

function compactNodes(nodes: Array<HirTreeNode | null>): HirTreeNode[] {
  return nodes.filter((node): node is HirTreeNode => Boolean(node));
}

function compact(values: string[]): string[] {
  return values.filter((value) => value.length > 0);
}

function stringValue(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function formatValue(value: unknown): string {
  if (value === null || value === undefined) {
    return '';
  }
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  return JSON.stringify(value);
}

function searchText(values: unknown[]): string {
  return values.map((value) => formatValue(value).toLowerCase()).join(' ');
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === 'object' && !Array.isArray(value);
}
</script>

<style scoped>
.hir-tree {
  display: grid;
  gap: 10px;
}

.hir-tree__toolbar {
  display: flex;
  align-items: center;
  gap: 10px;
}

.hir-tree__toolbar :deep(.el-input) {
  max-width: 320px;
}

.hir-tree__toolbar span {
  color: var(--cy-subtle);
  font-size: 12px;
}

.hir-tree__tree {
  max-height: 560px;
  overflow: auto;
  border: 1px solid var(--cy-line-soft);
  border-radius: 8px;
  background: rgba(8, 13, 20, 0.32);
  padding: 6px;
}

.hir-tree__tree :deep(.el-tree-node__content) {
  min-height: 32px;
}

.hir-tree__tree :deep(.el-tree-node__content:hover) {
  background: rgba(82, 168, 255, 0.08);
}

.hir-tree__node {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-width: 0;
  width: 100%;
  padding-right: 8px;
}

.hir-tree__node-main {
  display: flex;
  align-items: center;
  gap: 8px;
  min-width: 0;
}

.hir-tree__kind {
  flex: 0 0 auto;
  border-color: rgba(93, 198, 255, 0.34);
  color: #9edfff;
  background: rgba(93, 198, 255, 0.08);
  font-family: var(--cy-font-mono);
}

.hir-tree__label {
  overflow: hidden;
  color: var(--cy-text);
  font-family: var(--cy-font-mono);
  font-size: 12px;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.hir-tree__detail {
  overflow: hidden;
  flex: 0 1 auto;
  max-width: 54%;
  color: var(--cy-subtle);
  font-family: var(--cy-font-mono);
  font-size: 12px;
  text-align: right;
  text-overflow: ellipsis;
  white-space: nowrap;
}

@media (max-width: 760px) {
  .hir-tree__node {
    align-items: flex-start;
    flex-direction: column;
    gap: 4px;
  }

  .hir-tree__detail {
    max-width: 100%;
    padding-left: 52px;
    text-align: left;
  }
}
</style>
