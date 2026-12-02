import assert from 'node:assert/strict'
import test from 'node:test'
import {
  environmentAssistantCount,
  environmentSetCounts,
  environmentSetPayload,
  environmentUsagesByAssistant,
  filterEnvironmentSets
} from '../src/pages/lens/environmentVariableHelpers.js'

const rows = [
  {
    name: 'GitHub',
    keys: ['GH_TOKEN'],
    enabled: true,
    usages: [
      { assistant_uuid: 'one' },
      { assistant_uuid: 'one' },
      { assistant_uuid: 'two' }
    ]
  },
  { name: 'Empty', keys: ['OTHER'], enabled: false, usages: [] }
]

test('environment set filters search variable names and combine with status', () => {
  assert.deepEqual(environmentSetCounts(rows), {
    all: 2,
    enabled: 1,
    unused: 1,
    disabled: 1
  })
  assert.deepEqual(filterEnvironmentSets(rows, 'enabled', 'gh_token'), [
    rows[0]
  ])
  assert.deepEqual(filterEnvironmentSets(rows, 'unused', 'github'), [])
  assert.deepEqual(filterEnvironmentSets(rows, 'disabled', ''), [rows[1]])
  assert.equal(environmentAssistantCount(rows[0]), 2)
})

test('editing sends only changed values and explicit removals', () => {
  const form = {
    name: ' Set ',
    description: ' Test ',
    enabled: true,
    updatedAt: 'version',
    originalKeys: ['FIRST', 'SECOND', 'THIRD'],
    values: [
      { key: 'FIRST', value: 'revealed-but-unchanged', modified: false },
      { key: 'SECOND', value: 'replacement', modified: true },
      { key: ' NEW ', value: 'new', modified: true }
    ]
  }
  assert.deepEqual(environmentSetPayload(form, 'edit'), {
    name: 'Set',
    description: 'Test',
    enabled: true,
    value_updates: [
      { key: 'SECOND', value: 'replacement' },
      { key: 'NEW', value: 'new' }
    ],
    removed_keys: ['THIRD'],
    expected_updated_at: 'version'
  })
  form.values.push({ key: 'THIRD', value: 'readded', modified: true })
  const readded = environmentSetPayload(form, 'edit')
  assert.deepEqual(readded.removed_keys, [])
  assert.deepEqual(readded.value_updates.at(-1), {
    key: 'THIRD',
    value: 'readded'
  })
})

test('usage rows group multiple resources under each assistant', () => {
  const usages = [
    {
      assistant_uuid: 'a',
      assistant_name: 'Assistant A',
      resource_name: 'Skill One'
    },
    {
      assistant_uuid: 'a',
      assistant_name: 'Assistant A',
      resource_name: 'MCP Two'
    },
    {
      assistant_uuid: 'a',
      assistant_name: 'Assistant A',
      resource_name: 'Skill One'
    },
    {
      assistant_uuid: 'b',
      assistant_name: 'Assistant B',
      resource_name: 'Skill One'
    }
  ]
  assert.deepEqual(environmentUsagesByAssistant(usages), [
    {
      assistantUuid: 'a',
      assistantName: 'Assistant A',
      resources: ['Skill One', 'MCP Two']
    },
    {
      assistantUuid: 'b',
      assistantName: 'Assistant B',
      resources: ['Skill One']
    }
  ])
})
