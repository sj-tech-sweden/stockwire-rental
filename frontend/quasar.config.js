import { configure } from 'quasar/wrappers'
import { createRequire } from 'module'

const require = createRequire(import.meta.url)
const pkg = require('./package.json')

export default configure(function () {
  const runningInContainer = Boolean(process.env.KUBERNETES_SERVICE_HOST || process.env.DOCKER)
  const usePolling = process.env.CHOKIDAR_USEPOLLING
    ? process.env.CHOKIDAR_USEPOLLING === 'true'
    : runningInContainer
  const parsePositiveInteger = (value, fallback) => {
    const normalized = String(value ?? '').trim()
    if (!/^\d+$/.test(normalized)) {
      return fallback
    }

    const parsed = Number(normalized)
    return Number.isInteger(parsed) && parsed > 0 ? parsed : fallback
  }
  const watchInterval = parsePositiveInteger(process.env.CHOKIDAR_INTERVAL, 350)
  const watchBinaryInterval = parsePositiveInteger(process.env.CHOKIDAR_BINARY_INTERVAL, 700)

  return {
    supportTS: false,
    boot: ['axios', 'i18n', 'theme', 'realtime-sync', 'orbit-sync', 'auto-save', 'metrics'],
    css: ['app.css'],
    extras: ['material-icons'],
    build: {
      target: {
        browser: ['es2022', 'firefox115', 'chrome115', 'safari14'],
        node: 'node20'
      },
      env: {
        APP_VERSION: pkg.version,
      },
      vueRouterMode: 'history',
      extendViteConf(viteConf) {
        const currentWatch = viteConf.server?.watch || {}
        const currentIgnored = Array.isArray(currentWatch.ignored)
          ? currentWatch.ignored
          : currentWatch.ignored
            ? [currentWatch.ignored]
            : []

        const ignored = [
          ...currentIgnored,
          '**/.git/**',
          '**/.quasar/**',
          '**/dist/**',
          '**/coverage/**',
          '**/test-results/**',
          '**/playwright-report/**',
          '**/node_modules/**'
        ]

        viteConf.server = {
          ...(viteConf.server || {}),
          watch: {
            ...currentWatch,
            ignored,
            usePolling,
            interval: watchInterval,
            binaryInterval: watchBinaryInterval,
            awaitWriteFinish: {
              stabilityThreshold: 200,
              pollInterval: 100
            }
          }
        }
      }
    },
    pwa: {
      workboxMode: 'GenerateSW',
      injectRegister: 'auto',
      swFilename: 'service-worker.js',
      manifestFilename: 'manifest.webmanifest',
      // Quasar merges the returned options into its own (lists are added to its lists).
      extendPWAGenerateSWOptions() {
        return {
          // Shows push messages and opens the app when someone clicks one.
          importScripts: ['/push-handler.js'],
          // The container writes the API address to this file at start, so a device must not
          // keep the copy from its first visit.
          globIgnores: ['**/env-config.js'],
          // nginx forwards these paths to the backend. Opening one must not show the app instead.
          navigateFallbackDenylist: [
            /^\/(api|mcp|oauth|\.well-known|docs|openapi\.json|metrics)(\/|$|\?)/
          ],
          runtimeCaching: [
            {
              urlPattern: /\/env-config\.js$/,
              handler: 'NetworkFirst',
              options: {
                cacheName: 'runtime-config',
                networkTimeoutSeconds: 3,
                cacheableResponse: {
                  statuses: [200]
                }
              }
            }
          ]
        }
      },
      manifest: {
        name: 'Stockwire Rental',
        short_name: 'Stockwire',
        description: 'Offline-capable rental inventory management for Stockwire.',
        start_url: '/',
        scope: '/',
        display: 'standalone',
        orientation: 'any',
        background_color: '#11181D',
        theme_color: '#182228',
        icons: [
          {
            src: 'icons/icon-192x192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'any'
          },
          {
            src: 'icons/icon-192x192.png',
            sizes: '192x192',
            type: 'image/png',
            purpose: 'maskable'
          },
          {
            src: 'icons/icon-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'any'
          },
          {
            src: 'icons/icon-512x512.png',
            sizes: '512x512',
            type: 'image/png',
            purpose: 'maskable'
          }
        ],
        shortcuts: [
          {
            name: 'New job',
            short_name: 'New job',
            description: 'Create a new job',
            url: '/jobs?new=1'
          },
          {
            name: 'Scan',
            short_name: 'Scan',
            description: 'Scan a barcode or QR code',
            url: '/scan'
          },
          {
            name: 'Inventory',
            short_name: 'Inventory',
            description: 'Browse the equipment inventory',
            url: '/inventory'
          },
          {
            name: 'Maintenance',
            short_name: 'Maintenance',
            description: 'View maintenance tasks',
            url: '/maintenance'
          }
        ]
      }
    },
    devServer: {
      host: '0.0.0.0',
      port: 9000,
      open: false
    },
    framework: {
      config: {
        brand: {
          primary: '#3F873F',
          secondary: '#26A69A',
          accent: '#35A853',
          dark: '#0C1114',
          positive: '#3F873F',
          negative: '#E65656',
          info: '#3F873F',
          warning: '#F7B84B'
        }
      },
      plugins: ['Dark', 'Notify', 'Dialog']
    }
  }
})
