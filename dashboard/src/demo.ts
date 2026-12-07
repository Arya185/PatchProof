// Public static demonstration mode (build-time). Local execution is unchanged when VITE_DEMO_MODE is not "true".
export const DEMO = import.meta.env.VITE_DEMO_MODE === "true";
