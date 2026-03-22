import { buildApiUrl } from '@/config/api';
import { getRawFetch } from '@/auth/authFetch';

export interface BootstrapConfig {
  app_name: string;
  environment: string;
  frontend_url: string;
  backend_public_url: string;
  auth_mode: string;
  ai_provider: string;
}

let _config: BootstrapConfig | null = null;

export const fetchBootstrapConfig = async (): Promise<BootstrapConfig | null> => {
  if (_config) return _config;
  try {
    const res = await getRawFetch()(buildApiUrl('/api/config/bootstrap'));
    if (res.ok) {
      _config = (await res.json()) as BootstrapConfig;
    }
  } catch (err) {
    console.warn('Failed to fetch bootstrap config', err);
  }
  return _config;
};

export const getBootstrapConfig = (): BootstrapConfig | null => _config;
