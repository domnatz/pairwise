import { ChevronLeftIcon, ChevronRightIcon } from "@heroicons/react/24/outline";
import { Button } from "./button";

export function Pagination({
  page,
  total,
  size,
  onChange,
}: {
  page: number;
  total: number;
  size: number;
  onChange: (page: number) => void;
}) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="pagination">
      <span>
        {total ? (page - 1) * size + 1 : 0}–{Math.min(page * size, total)} of{" "}
        {total.toLocaleString("en")}
      </span>
      <nav aria-label="Pagination">
        <Button
          type="button"
          variant="outline"
          aria-label="Previous page"
          disabled={page <= 1}
          onClick={() => onChange(page - 1)}
        >
          <ChevronLeftIcon width={17} height={17} />
        </Button>
        <span>
          {page} / {pages}
        </span>
        <Button
          type="button"
          variant="outline"
          aria-label="Next page"
          disabled={page >= pages}
          onClick={() => onChange(page + 1)}
        >
          <ChevronRightIcon width={17} height={17} />
        </Button>
      </nav>
    </div>
  );
}
