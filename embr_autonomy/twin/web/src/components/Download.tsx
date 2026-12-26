import { Id } from './Value';

/** The whole recording as files: everything in one archive, or only the path. */
export function Download({ id }: { id: string }) {
  const url = (format: string) => `/api/replays/${id}/download?format=${format}`;
  return (
    <span className="download" data-testid="download">Download <a href={url('zip')} download>all files</a><a href={url('csv')} download><Id>CSV</Id></a><a href={url('json')} download><Id>JSON</Id></a></span>
  );
}
