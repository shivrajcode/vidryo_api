import { useEffect, useState, type FormEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";

interface Book {
  id: string;
  title: string;
  author: string | null;
  isbn: string | null;
  category: string | null;
  language: string;
  total_copies: number;
  available_copies: number;
  shelf: string | null;
}

export default function Library() {
  usePageTitle("Library Assistant");

  const [books, setBooks] = useState<Book[]>([]);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let active = true;

    async function loadBooks() {
      setLoading(true);
      setError(null);

      try {
        const params = new URLSearchParams({
          page: "1",
          page_size: "50",
        });

        if (search.trim()) params.set("q", search.trim());

        const result = await api<Book[]>(
          `/api/operations/library/books?${params.toString()}`
        );

        if (active) setBooks(result);
      } catch (err) {
        if (active) setError(err as Error);
      } finally {
        if (active) setLoading(false);
      }
    }

    void loadBooks();

    return () => {
      active = false;
    };
  }, [search, reload]);

  function handleSearch(event: FormEvent) {
    event.preventDefault();
    setSearch(query.trim());
  }

  return (
    <div className="page">
      <div className="row-between">
        <div>
          <h2>Library Assistant</h2>
          <p className="muted lead">
            Search books available in your school's Library.
          </p>
        </div>
      </div>

      <form className="row-gap" onSubmit={handleSearch}>
        <input
          type="search"
          placeholder="Search by book title, author or category"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />

        <button type="submit" disabled={loading}>
          Search
        </button>

        <button
          type="button"
          className="secondary"
          onClick={() => {
            setQuery("");
            setSearch("");
          }}
        >
          Clear
        </button>
      </form>

      <ErrorBanner
        error={error}
        onRetry={() => setReload((value) => value + 1)}
      />

      <div className="row-between">
        <h3>Book catalogue</h3>
        <span className="muted small">
          {books.length} books displayed
        </span>
      </div>

      {loading ? (
        <Skeleton className="line" />
      ) : books.length === 0 ? (
        <div className="card">
          <p>No books found.</p>
        </div>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Book title</th>
                <th>Author</th>
                <th>Category</th>
                <th>Available</th>
                <th>Shelf</th>
              </tr>
            </thead>
            <tbody>
              {books.map((book) => (
                <tr key={book.id}>
                  <td>{book.title}</td>
                  <td>{book.author || "—"}</td>
                  <td>{book.category || "—"}</td>
                  <td>
                    {book.available_copies} / {book.total_copies}
                  </td>
                  <td>{book.shelf || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}