let slots = [];
let cursor = 0;
let effects = [];
const slot = (create) => {
  const index = cursor++;
  if (!(index in slots)) slots[index] = create();
  return index;
};
export const fakeHooks = {
  useState: (initial) => {
    const index = slot(() => (typeof initial === 'function' ? initial() : initial));
    return [slots[index], (next) => {
      slots[index] = typeof next === 'function' ? next(slots[index]) : next;
    }];
  },
  useRef: (current) => slots[slot(() => ({ current }))],
  useEffect: (effect) => {
    slot(() => effects.push(effect));
  },
  useCallback: (callback) => callback,
  useMemo: (create) => create(),
  useId: () => 'id',
};
const collect = (node, type, found) => {
  if (Array.isArray(node)) node.forEach((item) => collect(item, type, found));
  else if (node?.props) {
    if (node.type === type) found.push(node);
    Object.values(node.props).forEach((value) => {
      if (typeof value === 'object') collect(value, type, found);
    });
  }
  return found;
};
export const mount = (Component, props = {}) => {
  slots = [];
  effects = [];
  const render = () => {
    cursor = 0;
    return Component(props);
  };
  render();
  effects.forEach((effect) => effect());
  return (type) => collect(render(), type, []);
};