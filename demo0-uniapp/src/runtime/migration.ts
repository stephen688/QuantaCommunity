import {
  onHide, onLoad, onPageScroll, onPullDownRefresh, onReachBottom, onReady, onResize,
  onShareAppMessage, onShareTimeline, onShow, onTabItemTap, onUnload,
} from '@dcloudio/uni-app';
import { getCurrentInstance, nextTick, onBeforeUnmount, onMounted, type PropType } from 'vue';
import { createViewController, type ViewController, type ViewDefinition } from './view-controller';

const pageControllers = new WeakMap<object, ViewController>();

export function definePageController<
  Data extends WechatMiniprogram.Page.DataOption,
  Custom extends WechatMiniprogram.Page.CustomOption,
>(definition: WechatMiniprogram.Page.Options<Data, Custom>): ViewDefinition {
  return definition as unknown as ViewDefinition;
}

export function defineComponentController<
  Data extends WechatMiniprogram.Component.DataOption,
  Properties extends WechatMiniprogram.Component.PropertyOption,
  Methods extends WechatMiniprogram.Component.MethodOption,
>(definition: WechatMiniprogram.Component.Options<Data, Properties, Methods, []>): ViewDefinition {
  return definition as unknown as ViewDefinition;
}

function usePlatform() {
  const instance = getCurrentInstance();
  const scope = () => (instance?.proxy as { $scope?: WechatMiniprogram.Page.TrivialInstance } | undefined)?.$scope;
  return {
    scope,
    platform: {
      getTabBar: () => scope()?.getTabBar?.(),
      createSelectorQuery: () => scope()?.createSelectorQuery?.() ?? wx.createSelectorQuery(),
      createIntersectionObserver: (options: WechatMiniprogram.CreateIntersectionObserverOption = {}) =>
        scope()?.createIntersectionObserver?.(options) ?? wx.createIntersectionObserver(scope() ?? {}, options),
    },
    afterRender(callback: () => unknown) {
      void nextTick(() => wx.nextTick(() => { callback(); }));
    },
  };
}

export function useMigrationPage(definition: ViewDefinition) {
  const platform = usePlatform();
  const view = createViewController(definition, platform);
  onLoad(() => {
    const page = platform.scope();
    if (page) pageControllers.set(page, view.controller);
  });
  const hooks = {
    onLoad, onReady, onShow, onHide, onUnload, onPullDownRefresh, onReachBottom,
    onPageScroll, onResize, onTabItemTap, onShareAppMessage, onShareTimeline,
  };
  for (const [name, hook] of Object.entries(hooks)) {
    const handler = view.methods[name];
    if (handler) (hook as (fn: (...args: any[]) => any) => void)(handler);
  }
  return view;
}

export function updatePageState(page: object, changes: Record<string, unknown>): void {
  pageControllers.get(page)?.setData(changes);
}

export function migrationProps(definition: ViewDefinition): Record<string, { type?: PropType<any> | null; default?: unknown }> {
  return Object.fromEntries(Object.entries(definition.properties ?? {}).map(([key, property]) => {
    const descriptor = typeof property === 'function' || property == null ? { type: property } : property;
    const type = descriptor.optionalTypes?.length ? [descriptor.type, ...descriptor.optionalTypes] : descriptor.type;
    if (!('value' in descriptor)) return [key, { type }];
    const value = descriptor.value;
    const defaultValue = value && typeof value === 'object'
      ? () => JSON.parse(JSON.stringify(value))
      : value;
    return [key, { type, default: defaultValue }];
  }));
}

export function useMigrationComponent(
  definition: ViewDefinition,
  props: Readonly<Record<string, unknown>>,
  emit: (name: string, event: { detail: unknown }) => void,
) {
  const view = createViewController(definition, { ...usePlatform(), props, emit });
  const { attached, ready, detached } = definition.lifetimes ?? {};
  if (attached || ready) onMounted(() => {
    attached?.call(view.controller);
    ready?.call(view.controller);
  });
  if (detached) onBeforeUnmount(() => detached.call(view.controller));
  return view;
}
