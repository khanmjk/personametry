import type { AboutService } from './aboutService';

describe('About articles', () => {
  const originalFetch = global.fetch;
  const fetchMock = jest.fn();
  let aboutService: AboutService;
  beforeEach(() => {
    jest.resetModules();
    aboutService = jest.requireActual('./aboutService').aboutService;
    global.fetch = fetchMock;
    fetchMock.mockReset();
  });

  afterEach(() => {
    global.fetch = originalFetch;
    jest.useRealTimers();
  });

  it('aborts a stalled file and permits retries without adding a third-party script', async () => {
    jest.useFakeTimers();
    fetchMock.mockImplementation((_url, { signal }) => new Promise((_resolve, reject) => {
      signal.addEventListener('abort', () => reject(new Error('aborted')));
    }));
    const result = expect(aboutService.getPersonametryPosts()).rejects.toThrow('aborted');
    await jest.advanceTimersByTimeAsync(5000);
    await result;
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(document.querySelector('script[src*="blogspot.com"]')).toBeNull();
  });

  it('handles an unavailable or empty article feed without caching a failed response', async () => {
    fetchMock.mockResolvedValueOnce({ ok: false });
    await expect(aboutService.getPersonametryPosts()).rejects.toThrow('unavailable');
    fetchMock.mockResolvedValueOnce({ ok: true, json: async () => ({ feed: {} }) });
    await expect(aboutService.getPersonametryPosts()).resolves.toEqual([]);
  });

  it('loads a single same-origin snapshot, sorts articles and ignores unsafe links', async () => {
    const article = (url: string, published: string) => ({
      title: { $t: 'Test article' },
      summary: { $t: 'Plain text only' },
      published: { $t: published },
      link: [{ rel: 'alternate', href: url }],
      media$thumbnail: { url: 'data:text/html,unused' },
    });
    const entry = [
      article('https://example.com/earlier', '2026-01-01'),
      null,
      { ...article('https://example.com/bad', '2027-01-01'), title: { $t: {} } },
      article('javascript:void(0)', '2027-02-01'),
      article('https://example.com/later', '2027-01-01'),
    ];
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({ feed: { entry } }) });
    const [posts, again] = await Promise.all([
      aboutService.getPersonametryPosts(), aboutService.getPersonametryPosts(),
    ]);
    expect(posts).toEqual(again);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][0]).toBe('data/blog.json');
    expect(posts.map(post => post.url)).toEqual(['https://example.com/later', 'https://example.com/earlier']);
    expect(posts[0]).toMatchObject({ title: 'Test article', summary: 'Plain text only', thumbnail: null });
  });
});
