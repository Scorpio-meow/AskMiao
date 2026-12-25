import api, { SessionEndedError, endSession, User } from './api';
import { requestErrorMessage } from '../components/LlmConnections/requestErrorMessage';
import { describeRequestError } from '../utils/secureLogger';
import { resetSession } from '../utils/sessionReset';
import { clearAuth, storedTokenOwner } from '../utils/tokenUtils';
const TOKEN_KEY = 'access_token';
const USER_KEY = 'user_info';
export interface Tokens {
  access_token: string;
  refresh_token: string;
  token_type: string;
}
export interface LoginNotice {
  message: string;
  severity: 'info' | 'warning';
}
export const LOGOUT_UNCONFIRMED_NOTICE: LoginNotice = {
  message: '無法向伺服器確認登出，這個瀏覽器中的登入憑證可能仍然有效。若在共用電腦上，請待連線恢復後重新登入再登出一次，或清除此網站的 Cookie。',
  severity: 'warning',
};
export interface RegistrationStatus {
  enabled: boolean;
  emailVerification: boolean;
}
export type NewAccount = { username: string; password: string } & ({ email: string } | { token: string });
export interface RegisterLoginResult {
  success: boolean;
  user?: User;
  tokens?: Tokens;
  error?: string;
}
const withTimeout = async <T>(
  promiseCreator: (signal: AbortSignal) => Promise<T>,
  timeoutMs: number = 45000
): Promise<T> => {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const result = await promiseCreator(controller.signal);
    clearTimeout(timeoutId);
    return result;
  } catch (error: any) {
    clearTimeout(timeoutId);
    if (error.name === 'AbortError' || error.name === 'CanceledError') {
      const timeoutError = new Error('請求超時，請稍後再試') as any;
      timeoutError.isTimeout = true;
      throw timeoutError;
    }
    throw error;
  }
};
class AuthService {
  async register(account: NewAccount): Promise<RegisterLoginResult> {
    const path = 'token' in account ? '/auth/register/complete' : '/auth/register';
    try {
      const response = await withTimeout(
        (signal) => api.post<{ user: User; tokens: Tokens }>(path, account, { signal }),
        45000
      );
      const { user, tokens } = response.data;
      this.startSession(tokens, user);
      return { success: true, user, tokens };
    } catch (error: any) {
      console.error('註冊失敗:', describeRequestError(error));
      return {
        success: false,
        error: error.isTimeout ? error.message : requestErrorMessage(error, '註冊失敗')
      };
    }
  }
  async login(username: string, password: string): Promise<RegisterLoginResult> {
    try {
      const response = await withTimeout(
        (signal) => api.post<{ user: User; tokens: Tokens }>('/auth/login', {
          username,
          password
        }, { signal }),
        45000
      );
      const { user, tokens } = response.data;
      this.startSession(tokens, user);
      return { success: true, user, tokens };
    } catch (error: any) {
      console.error('登入失敗:', describeRequestError(error));
      let errorMessage = error.isTimeout ? error.message : '登入失敗';
      if (!error.isTimeout && error.response?.data?.detail) {
        const detail = error.response.data.detail;
        if (Array.isArray(detail)) {
          errorMessage = detail.map((err: any) => err.msg || err).join(', ');
        } else if (typeof detail === 'string') {
          errorMessage = detail;
        } else if (typeof detail === 'object') {
          errorMessage = detail.msg || JSON.stringify(detail);
        }
      }
      return {
        success: false,
        error: errorMessage
      };
    }
  }
  logout(): Promise<boolean> {
    return endSession();
  }
  async getCurrentUser(): Promise<User> {
    try {
      const response = await withTimeout(
        (signal) => api.get<User>('/auth/me', { signal }),
        90000
      );
      return this.saveOwnProfile(response.data);
    } catch (error: any) {
      if (error.isTimeout && import.meta.env.DEV) {
        console.debug('getCurrentUser timeout (DevTunnels may be slow)');
      }
      throw error;
    }
  }
  async changePassword(currentPassword: string, newPassword: string, confirmPassword: string): Promise<{ success: boolean; message?: string; error?: string }> {
    try {
      const response = await withTimeout(
        (signal) => api.post<{ message: string }>('/auth/change-password', {
          current_password: currentPassword,
          new_password: newPassword,
          confirm_password: confirmPassword
        }, { signal }),
        45000
      );
      clearAuth();
      return { success: true, message: response.data.message };
    } catch (error: any) {
      console.error('修改密碼失敗:', describeRequestError(error));
      const errorMsg = error.isTimeout ? error.message : (error.response?.data?.detail || '修改密碼失敗');
      return {
        success: false,
        error: errorMsg
      };
    }
  }
  async getRegistrationStatus(): Promise<RegistrationStatus> {
    const { data } = await withTimeout(
      (signal) => api.get<{ enabled: boolean; email_verification: boolean }>('/auth/registration', { signal }),
      10000
    );
    return { enabled: data.enabled, emailVerification: data.email_verification };
  }
  async requestRegistrationEmail(email: string): Promise<void> {
    await withTimeout((signal) => api.post('/auth/register/email', { email }, { signal }));
  }
  async updateEmail(email: string, currentPassword: string): Promise<{ user: User; verificationSent: boolean }> {
    const response = await withTimeout((signal) => api.put<User & { verification_sent: boolean }>('/auth/me', {
      email,
      current_password: currentPassword
    }, { signal }));
    const { verification_sent: verificationSent, ...user } = response.data;
    return { user: this.saveOwnProfile(user), verificationSent };
  }
  async confirmEmail(token: string): Promise<User> {
    const response = await withTimeout((signal) => api.post<User>('/auth/me/email/confirm', { token }, { signal }));
    return this.saveOwnProfile(response.data);
  }
  private saveOwnProfile(user: User): User {
    if (String(user.id) !== storedTokenOwner()) throw new SessionEndedError();
    this.saveUser(user);
    return user;
  }
  private startSession(tokens: Tokens, user: User) {
    resetSession();
    this.saveTokens(tokens);
    this.saveUser(user);
  }
  saveTokens(tokens: Tokens) {
    if (tokens.access_token) {
      localStorage.setItem(TOKEN_KEY, tokens.access_token);
    }
  }
  saveUser(user: User) {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  }
  getAccessToken(): string | null {
    return localStorage.getItem(TOKEN_KEY);
  }
  getUser(): User | null {
    const userStr = localStorage.getItem(USER_KEY);
    try {
      return userStr ? JSON.parse(userStr) as User : null;
    } catch {
      return null;
    }
  }
  isAuthenticated(): boolean {
    return !!this.getAccessToken();
  }
}
const authService = new AuthService();
export default authService;