import { request } from '@umijs/max';
import routes from '../config/routes';
import { getInitialState } from './app';

jest.mock('@umijs/max', () => ({ request: jest.fn() }));

describe('public dashboard routes', () => {
  it.each(['/', '/user', '/user/login'])('redirects %s to the dashboard without a form', path => {
    const route = routes.find(item => item.path === path);
    expect(route?.redirect).toBe('/dashboard');
    expect(route?.component).toBeUndefined();
    expect(routes.find(item => item.path === '/dashboard')?.component).toBe('./Personametry');
  });

  it('initializes with public settings and no account request or mock administrator', async () => {
    const state = await getInitialState();
    expect(state.settings?.title).toBe('Personametry');
    expect(state.currentUser).toBeUndefined();
    expect(request).not.toHaveBeenCalled();
  });
});
