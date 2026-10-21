import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { createRequire } from 'node:module'
import { fileURLToPath } from 'node:url'

const repo = process.argv[2] || fileURLToPath(new URL('..', import.meta.url))
const candidate = process.argv[3]
const require = createRequire(path.resolve(repo, 'package.json'))
const ts = require('typescript')
const { parse, compileScript, compileTemplate } = require('@vue/compiler-sfc')
const { vModelText } = require('vue')
const read = (name, relative) => fs.readFileSync(candidate ? path.join(candidate, name) : path.join(repo, relative), 'utf8')
const toolbar = read('ItemsToolbar.vue', 'src/components/items/ItemsToolbar.vue')
const dialog = read('useDialogLayer.ts', 'src/composables/useDialogLayer.ts')

// Execute the real dialog helper with deterministic DOM and nextTick boundaries.
let ticks = []
let focusCalls = []
class Element {
  constructor(name) { this.name = name; this.isConnected = true }
  closest() { return null }
  getClientRects() { return [1] }
  focus() { focusCalls.push(this.name) }
}
const search = new Element('search')
const fallback = new Element('sidebar')
const root = { inert: false }
const document = {
  activeElement: search,
  body: { style: { overflow: '' } },
  getElementById: () => root,
  addEventListener() {}, removeEventListener() {},
  querySelectorAll: () => [fallback],
}
const js = ts.transpileModule(dialog.replace(/^import .*$/gm, '').replace(/\bexport /g, ''), {
  compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext },
}).outputText
const useDialogLayer = new Function('nextTick', 'onUnmounted', 'document', 'HTMLElement', 'getComputedStyle',
  js + '\nreturn useDialogLayer')(
    callback => { ticks.push(callback) }, () => {}, document, Element, () => ({ visibility: 'visible' }),
  )
const flush = () => { const pending = ticks; ticks = []; pending.forEach(callback => callback()) }
const open = { value: false }
const layer = useDialogLayer({ open, containerRef: { value: null } })
layer.deactivate()
layer.deactivate()
flush()
assert.deepEqual(focusCalls, [], 'A never-opened dialog must not steal search focus on item changes')
open.value = true
layer.activate()
layer.activate()
assert.equal(root.inert, true)
assert.equal(document.body.style.overflow, 'hidden')
flush()
open.value = false
layer.deactivate()
flush()
assert.deepEqual(focusCalls, ['search'], 'Closing a real dialog must still restore its trigger')
assert.equal(root.inert, false)
assert.equal(document.body.style.overflow, '')
layer.deactivate()
flush()
assert.deepEqual(focusCalls, ['search'], 'Repeated close notifications must be harmless')
open.value = true
layer.activate()
flush()
layer.cleanup()
assert.equal(root.inert, false)
assert.equal(document.body.style.overflow, '')

// Compile the actual toolbar: its input must use Vue's IME-aware native directive.
const { descriptor } = parse(toolbar)
const script = compileScript(descriptor, { id: 'search-regression' })
const template = compileTemplate({
  source: descriptor.template.content, filename: 'ItemsToolbar.vue', id: 'search-regression',
  compilerOptions: { bindingMetadata: script.bindings },
})
assert.deepEqual(template.errors, [])
assert.match(template.code, /vModelText/, 'The search input must use the native composition-aware binding')
const handlers = new Map()
const values = []
const input = {
  value: '', composing: false,
  addEventListener(type, callback) { handlers.set(type, callback) },
  dispatchEvent(event) { handlers.get(event.type)?.({ target: input }) },
}
vModelText.created(input, { modifiers: {} }, { props: { 'onUpdate:modelValue': value => values.push(value) } })
const fire = type => handlers.get(type)?.({ target: input })
fire('compositionstart')
for (const value of ['c', 'ce', 'ceshi']) { input.value = value; fire('input') }
assert.deepEqual(values, [], 'Uncommitted pinyin must not update search or navigate')
input.value = '测试'
fire('compositionend')
assert.deepEqual(values, ['测试'], 'Selecting Chinese text must commit the completed query')
values.length = 0
for (const value of ['', 'c', 'ce', 'ceshi', '']) { input.value = value; fire('input') }
assert.deepEqual(values, ['', 'c', 'ce', 'ceshi', ''], 'English typing and clearing must continue to work')
console.log('PASS: inactive-dialog focus, real close/cleanup, toolbar compilation, IME composition, English typing and clearing')
