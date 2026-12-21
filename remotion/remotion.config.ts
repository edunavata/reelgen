import { Config } from "@remotion/cli/config";

// Modelos 3D empaquetados con el código (src/visual/tres/modelos/*.glb).
Config.overrideWebpackConfig((config) => ({
  ...config,
  module: {
    ...config.module,
    rules: [...(config.module?.rules ?? []), { test: /\.glb$/, type: "asset/resource" }],
  },
}));
