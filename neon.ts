import { defineConfig } from "@neon/config/v1";

// Settings for the hosted database, applied with `neon deploy`. PahadLink only uses Postgres.
// The tables come from backend/models.py, not from here.
export default defineConfig({
  auth: false,
  branch: (branch) => {
    if (branch.isDefault) {
      return {
        postgres: {
          // The smallest size, so the free plan's 100 CU-hours last about 400 hours awake.
          computeSettings: { autoscalingLimitMinCu: 0.25, autoscalingLimitMaxCu: 0.25 },
        },
      };
    }
    // Test branches delete themselves.
    return branch.exists ? {} : { ttl: "7d" };
  },
});
