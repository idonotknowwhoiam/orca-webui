import { mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { expect, test } from 'vitest'

test('mounts Vue in the test browser environment', () => {
  const component = defineComponent({ render: () => h('button', 'ORCA') })
  expect(mount(component).get('button').text()).toBe('ORCA')
})
