import type { BlogPost } from '@/models/about';

type BloggerEntry = {
  id?: { $t?: string };
  title?: { $t?: string };
  summary?: { $t?: string };
  published?: { $t?: string };
  updated?: { $t?: string };
  link?: { rel?: string; href?: string }[];
  media$thumbnail?: { url?: string };
};

const REQUEST_TIMEOUT_MS = 5000;
const SUMMARY_LENGTH = 180;

function httpsUrl(value: unknown): string | null {
  if (typeof value !== 'string') return null;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

function mapPost(entry: BloggerEntry): BlogPost | null {
  if (!Array.isArray(entry?.link)) return null;
  const url = httpsUrl(entry.link.find(link => link?.rel === 'alternate')?.href);
  const title = entry.title?.$t;
  const summary = entry.summary?.$t ?? '';
  const published = entry.published?.$t ?? entry.updated?.$t ?? '';
  if (!url || typeof title !== 'string' || typeof summary !== 'string' ||
      typeof published !== 'string' || !Number.isFinite(Date.parse(published))) return null;
  return {
    id: typeof entry.id?.$t === 'string' && entry.id.$t ? entry.id.$t : url,
    title: title || 'Untitled',
    summary: summary.length > SUMMARY_LENGTH ? `${summary.slice(0, SUMMARY_LENGTH)}...` : summary,
    published,
    url,
    thumbnail: httpsUrl(entry.media$thumbnail?.url),
  };
}

export class AboutService {
  private static instance: AboutService | null = null;
  private cache: BlogPost[] | null = null;
  private pending: Promise<BlogPost[]> | null = null;

  static getInstance(): AboutService {
    if (!AboutService.instance) AboutService.instance = new AboutService();
    return AboutService.instance;
  }

  private constructor() {}

  async getPersonametryPosts(): Promise<BlogPost[]> {
    if (this.cache) return this.cache;
    if (this.pending) return this.pending;

    this.pending = this.fetchPosts();
    try {
      const posts = await this.pending;
      if (posts.length) this.cache = posts;
      return posts;
    } finally {
      this.pending = null;
    }
  }

  // Published alongside the dashboard. Article text is prepared at build time.
  private async fetchPosts(): Promise<BlogPost[]> {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch('data/blog.json', { signal: controller.signal });
      if (!response.ok) throw new Error('The article list is currently unavailable.');
      const data: { feed?: { entry?: BloggerEntry[] } } = await response.json();
      const entries = data.feed?.entry;
      if (!Array.isArray(entries)) return [];
      return entries
        .map(mapPost)
        .filter((post): post is BlogPost => post !== null)
        .sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
    } finally {
      clearTimeout(timeout);
    }
  }
}

export const aboutService = AboutService.getInstance();
