/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async headers() {
    const nx = [{ key: 'X-Robots-Tag', value: 'noindex, nofollow' }];
    return ['/', '/p/:k', '/l/:k', '/c/:k', '/cabinet', '/api/:path*'].map((source) => ({ source, headers: nx }));
  },
  async rewrites() {
    return { beforeFiles: [
      { source: '/', destination: '/api/view?p=friend' },
      { source: '/p/:k', destination: '/api/view?p=pult&k=:k' },
      { source: '/l/:k', destination: '/api/view?p=ladder&k=:k' },
      { source: '/cabinet', destination: '/api/view?p=cabinet' },
      { source: '/c/:k', destination: '/api/view?p=cabinet&k=:k' },
    ] };
  },
};
module.exports = nextConfig;
