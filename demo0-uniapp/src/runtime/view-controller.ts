import { nextTick, reactive, watch } from 'vue';

type Values = Record<string, any>;
type Handler = (this: ViewController, ...args: any[]) => unknown;

export interface ViewDefinition {
  data?: Values;
  properties?: Values;
  methods?: Record<string, Handler>;
  observers?: Record<string, Handler>;
  lifetimes?: { attached?: Handler; detached?: Handler; ready?: Handler };
  [field: string]: unknown;
}

export interface ViewController extends Values {
  data: Values;
  setData: (changes: Values, afterRender?: () => unknown) => void;
  triggerEvent: (name: string, detail?: unknown) => void;
}

interface ControllerOptions {
  props?: Readonly<Values>;
  emit?: (name: string, event: { detail: unknown }) => void;
  platform?: Values;
  afterRender?: (callback: () => unknown) => void;
}

function copyInitialValue(value: any): any {
  if (Array.isArray(value)) return value.map(copyInitialValue);
  if (value instanceof Map) return new Map([...value].map(([key, entry]) => [key, copyInitialValue(entry)]));
  if (value instanceof Set) return new Set([...value].map(copyInitialValue));
  if (value && Object.getPrototypeOf(value) === Object.prototype) {
    return Object.fromEntries(Object.entries(value).map(([key, entry]) => [key, copyInitialValue(entry)]));
  }
  return value;
}

function patchValue(target: Values, path: string, value: unknown) {
  const keys = path.replace(/\[(\d+)\]/g, '.$1').split('.');
  if (keys.some(key => !key || ['__proto__', 'constructor', 'prototype'].includes(key))) return;
  let object = target;
  for (const [index, key] of keys.slice(0, -1).entries()) {
    if (!object[key] || typeof object[key] !== 'object') {
      object[key] = /^\d+$/.test(keys[index + 1]) ? [] : {};
    }
    object = object[key];
  }
  object[keys[keys.length - 1]] = value;
}

/** Keeps the ported page logic on Vue's reactive state and preserves WeChat event payloads. */
export function createViewController(definition: ViewDefinition, options: ControllerOptions = {}) {
  const state = reactive<Values>({ ...copyInitialValue(definition.data ?? {}), ...options.props });
  const controller: ViewController = {
    ...options.platform,
    data: state,
    properties: state,
    setData(changes, callback) {
      for (const [path, value] of Object.entries(changes)) patchValue(state, path, value);
      if (callback) {
        if (options.afterRender) options.afterRender(() => callback.call(controller));
        else void nextTick(() => callback.call(controller));
      }
    },
    triggerEvent(name, detail = {}) { options.emit?.(name, { detail }); },
  };

  const methods: Record<string, (...args: any[]) => any> = {};
  const reserved = new Set(['data', 'properties', 'methods', 'observers', 'lifetimes', 'options']);
  const fields = definition.methods ?? definition;
  for (const [name, value] of Object.entries(fields)) {
    if (reserved.has(name)) continue;
    if (typeof value === 'function') {
      methods[name] = value.bind(controller);
      controller[name] = methods[name];
    } else {
      controller[name] = copyInitialValue(value);
    }
  }

  // Register observers first so Vue batches related property changes into one observer run.
  for (const [expression, handler] of Object.entries(definition.observers ?? {})) {
    const keys = expression.split(',').map(key => key.trim());
    watch(() => keys.map(key => state[key]), values => handler.apply(controller, values));
  }
  for (const key of Object.keys(options.props ?? {})) {
    watch(() => options.props?.[key], value => { state[key] = value; }, { flush: 'sync' });
  }

  return { state, controller, methods };
}
