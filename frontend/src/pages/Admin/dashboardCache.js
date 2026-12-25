import { onSessionReset } from '../../utils/sessionReset';
const CACHE_TTL = 3 * 60 * 1000;
let entry = null;
onSessionReset(() => {
  entry = null;
});
export const readDashboardCache = () => (entry && Date.now() - entry.timestamp < CACHE_TTL ? entry.data : null);
export const writeDashboardCache = (data) => {
  entry = { data, timestamp: Date.now() };
};