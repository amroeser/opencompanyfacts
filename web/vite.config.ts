import { defineConfig } from 'vite'
import { devtools } from '@tanstack/devtools-vite'

import { tanstackStart } from '@tanstack/react-start/plugin/vite'

import viteReact from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { nitro } from 'nitro/vite'

const config = defineConfig({
  resolve: { tsconfigPaths: true },
  plugins: [
    devtools(),
    // precompressed .gz/.br next to every public asset; nitro serves them by Accept-Encoding
    nitro({ rollupConfig: { external: [/^@sentry\//] }, compressPublicAssets: { gzip: true, brotli: true } }),
    tailwindcss(),
    tanstackStart(),
    viteReact(),
  ],
})

export default config
