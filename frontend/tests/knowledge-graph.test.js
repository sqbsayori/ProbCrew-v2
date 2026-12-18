import test from 'node:test'
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { fileURLToPath } from 'node:url'
import { dirname, join } from 'node:path'
import {
  buildFocusGraph,
  buildKnowledgeGraph,
  relationSets,
  wrongTraceSet,
} from '../features/knowledge/graph.js'

const here = dirname(fileURLToPath(import.meta.url))
const root = join(here, '..', '..')

test('knowledge graph lays out every DAG node and dependency edge deterministically', async () => {
  const dag = JSON.parse(await readFile(join(root, 'content', 'dag.json'), 'utf8'))
  const first = buildKnowledgeGraph(dag.items)
  const second = buildKnowledgeGraph(dag.items)
  assert.equal(first.nodes.length, 83)
  assert.equal(first.edges.length, 109)
  assert.equal(first.missingDependencies.length, 0)
  assert.ok(first.width > 0 && first.height > 0)
  assert.equal(new Set(first.nodes.map((node) => `${node.x}:${node.y}`)).size, first.nodes.length)
  assert.deepEqual(
    first.nodes.map((node) => [node.kc_id, node.x, node.y]),
    second.nodes.map((node) => [node.kc_id, node.x, node.y]),
  )
  assert.equal(first.byId.get('kc_event_operation').depth, 0)
})

test('focus graph keeps selected node and two dependency layers on both sides', () => {
  const graph = buildKnowledgeGraph([
    { kc_id: 'n0', name: '节点0', chapter: 1, depends_on: [] },
    { kc_id: 'n1', name: '节点1', chapter: 1, depends_on: ['n0'] },
    { kc_id: 'n2', name: '节点2', chapter: 1, depends_on: ['n1'] },
    { kc_id: 'n3', name: '节点3', chapter: 1, depends_on: ['n2'] },
    { kc_id: 'n4', name: '节点4', chapter: 1, depends_on: ['n3'] },
    { kc_id: 'n5', name: '节点5', chapter: 1, depends_on: ['n4'] },
    { kc_id: 'n6', name: '节点6', chapter: 1, depends_on: ['n5'] },
  ])
  const focus = buildFocusGraph(graph, 'n3', 2)
  assert.deepEqual([...focus.byId.keys()].sort(), ['n1', 'n2', 'n3', 'n4', 'n5'])
})

test('relation sets and wrong trace distinguish prerequisites from dependents', () => {
  const graph = buildKnowledgeGraph([
    { kc_id: 'a', name: '根', chapter: 1, depends_on: [] },
    { kc_id: 'b', name: '前置', chapter: 1, depends_on: ['a'] },
    { kc_id: 'c', name: '当前', chapter: 2, depends_on: ['b'] },
    { kc_id: 'd', name: '后续', chapter: 2, depends_on: ['c'] },
  ])
  const relations = relationSets(graph, 'c')
  assert.deepEqual([...relations.prerequisites].sort(), ['a', 'b'])
  assert.deepEqual([...relations.dependents], ['d'])
  assert.deepEqual(relations.directPrerequisites, ['b'])
  assert.deepEqual(relations.directDependents, ['d'])
  assert.deepEqual([...wrongTraceSet(graph, ['c'])].sort(), ['a', 'b', 'c'])
})
