import js from '@eslint/js'
import vue from 'eslint-plugin-vue'
import globals from 'globals'

// Only rules that find bugs and dead code. Style is not checked.
export default [
  { ignores: ['dist/**', '.quasar/**', 'node_modules/**', 'public/**', 'src-pwa/node_modules/**', 'test-results/**', '**/*.ts'] },
  js.configs.recommended,
  ...vue.configs['flat/essential'],
  {
    languageOptions: {
      globals: { ...globals.browser, ...globals.node, ...globals.serviceworker, ...globals.vitest }
    },
    rules: {
      'no-unused-vars': ['error', { args: 'none', caughtErrors: 'none', ignoreRestSiblings: true }],
      // Setting a value before "try" is clearer than leaving it undefined.
      'no-useless-assignment': 'off',
      'no-empty': ['error', { allowEmptyCatch: true }],
      'vue/multi-word-component-names': 'off'
    }
  }
]
