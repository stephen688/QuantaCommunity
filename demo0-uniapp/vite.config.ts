import { defineConfig, loadEnv } from "vite";
import uni from "@dcloudio/vite-plugin-uni";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_QUANTA_');
  return {
    plugins: [uni()],
    define: {
      __QUANTA_API_BASE_URL__: JSON.stringify(env.VITE_QUANTA_API_BASE_URL ?? ''),
      __QUANTA_SIMULATOR_LOGIN__: env.VITE_QUANTA_SIMULATOR_LOGIN === '1',
    },
  };
});
