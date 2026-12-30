import { Fragment, useState, type FormEvent } from "react";
import { usePageTitle } from "../components/AppShell";
import { ErrorBanner, Skeleton } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { useSchoolContext } from "../lib/schoolContext";
import { useApi } from "../lib/useApi";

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

interface LibraryLoan {
  id: string;
  book_id: string;
  book_title: string | null;
  author: string | null;
  student_id: string;
  student_name: string | null;
  student_code: string | null;
  issued_on: string | null;
  due_on: string | null;
  returned_on: string | null;
  is_overdue: boolean;
}

interface LibraryBorrowRequest {
  id: string;
  book_id: string;
  student_id: string;
  status: string;
  requested_at: string;
  book_title: string | null;
  author: string | null;
  available_copies: number | null;
  student_name: string | null;
  student_code: string | null;
}

export default function Library() {
  usePageTitle("Library Assistant");
  const me = useMe();
  const { selectedSchoolId, loading: schoolsLoading, error: schoolsError } =
    useSchoolContext();
  const needsSchool = me.role === "super_admin" && !selectedSchoolId;
  const canViewLoans = [
    "parent",
    "student",
    "school_admin",
    "super_admin",
    "staff",
  ].includes(me.role);
  const canReviewBorrowRequests = [
    "staff",
    "school_admin",
    "super_admin",
  ].includes(me.role);
  const loansPath = !canViewLoans || needsSchool
    ? null
    : me.role === "parent" || me.role === "student"
      ? "/api/operations/library/my-loans"
      : "/api/operations/library/loans";

  const {
    data: loans = [],
    loading: loansLoading,
    error: loansError,
    reload: reloadLoans,
  } = useApi<LibraryLoan[]>(loansPath);
  const requestsPath =
    !canReviewBorrowRequests || needsSchool
      ? null
      : "/api/operations/library/borrow-requests";

  const {
    data: borrowRequests = [],
    loading: requestsLoading,
    error: requestsError,
    reload: reloadRequests,
  } = useApi<LibraryBorrowRequest[]>(requestsPath);

  const [selectedBook, setSelectedBook] = useState<Book | null>(null);
  const [requestingBook, setRequestingBook] = useState(false);
  const [requestMessage, setRequestMessage] = useState("");
  const [requestError, setRequestError] = useState("");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const booksParams = new URLSearchParams({
    page: "1",
    page_size: "50",
  });

  if (search.trim()) booksParams.set("q", search.trim());

  const booksPath = needsSchool
    ? null
    : `/api/operations/library/books?${booksParams.toString()}`;

  const {
    data: books = [],
    loading,
    error,
    reload,
  } = useApi<Book[]>(booksPath);

  async function requestToBorrow(book: Book) {
    setRequestingBook(true);
    setRequestMessage("");
    setRequestError("");

    try {
      await api("/api/operations/library/borrow-requests", {
        method: "POST",
        body: { book_id: book.id },
      });

      setRequestMessage(
        `Your request for "${book.title}" was submitted successfully.`,
      );
    } catch (err) {
      setRequestError(
        err instanceof Error ? err.message : "Unable to submit your request.",
      );
    } finally {
      setRequestingBook(false);
    }
  }
  function handleSearch(event: FormEvent) {
    event.preventDefault();
    setSearch(query.trim());
  }

  if (me.role === "super_admin" && schoolsLoading) {
    return (
      <div className="page">
        <h2>Library Assistant</h2>
        <p className="muted">Loading schools...</p>
      </div>
    );
  }

  if (me.role === "super_admin" && schoolsError) {
    return (
      <div className="page">
        <h2>Library Assistant</h2>
        <ErrorBanner error={schoolsError} />
      </div>
    );
  }

  if (needsSchool) {
    return (
      <div className="page">
        <h2>Library Assistant</h2>
        <section className="panel">
          <div className="panel-body">
            <h3>No school selected</h3>
            <p className="muted">
              Select a school using the global school selector in the
              header before opening the Library Assistant.
            </p>
          </div>
        </section>
      </div>
    );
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
        onRetry={() => void reload()}
      />

      <div className="row-between">
        <h3>Book catalogue</h3>
        <span className="muted small">{books.length} books displayed</span>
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
                <Fragment key={book.id}>
                  <tr
                    key={book.id}
                    onClick={() =>
                      setSelectedBook(
                        selectedBook?.id === book.id ? null : book,
                      )
                    }
                    tabIndex={0}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        setSelectedBook(
                          selectedBook?.id === book.id ? null : book,
                        );
                      }
                    }}
                    aria-expanded={selectedBook?.id === book.id}
                    style={{ cursor: "pointer" }}
                  >
                    <td>
                      <strong>{book.title}</strong>
                    </td>
                    <td>{book.author || "—"}</td>
                    <td>{book.category || "—"}</td>
                    <td>
                      {book.available_copies} / {book.total_copies}
                    </td>
                    <td>{book.shelf || "—"}</td>
                  </tr>

                  {selectedBook?.id === book.id && (
                    <tr key={`${book.id}-details`}>
                      <td colSpan={5}>
                        <div className="library-book-details">
                          <div className="row-between">
                            <h3 className="library-book-details-title">
                              Book Details
                            </h3>
                            <button
                              type="button"
                              className="secondary"
                              onClick={() => setSelectedBook(null)}
                            >
                              Close
                            </button>
                          </div>

                          <h3 className="library-book-details-book-title">
                            {book.title}
                          </h3>

                          <div className="library-book-details-grid">
                            <p>
                              <strong>Author:</strong> {book.author || "—"}
                            </p>
                            <p>
                              <strong>ISBN:</strong> {book.isbn || "—"}
                            </p>
                            <p>
                              <strong>Category:</strong> {book.category || "—"}
                            </p>
                            <p>
                              <strong>Language:</strong> {book.language || "—"}
                            </p>
                            <p>
                              <strong>Available copies:</strong>{" "}
                              {book.available_copies} / {book.total_copies}
                            </p>
                            <p>
                              <strong>Shelf location:</strong>{" "}
                              {book.shelf || "—"}
                            </p>
                          </div>

                          {me.role === "student" && (
                            <div>
                              <button
                                type="button"
                                className="primary"
                                disabled={
                                  requestingBook || book.available_copies < 1
                                }
                                onClick={() => void requestToBorrow(book)}
                              >
                                {requestingBook
                                  ? "Submitting..."
                                  : "Request to Borrow"}
                              </button>

                              {requestMessage && (
                                <p className="success">{requestMessage}</p>
                              )}

                              {requestError && (
                                <p className="error">{requestError}</p>
                              )}
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {canReviewBorrowRequests && (
        <section className="card" style={{ marginBottom: "1.5rem" }}>
          <div className="row-between">
            <h2>Pending Borrow Requests</h2>
            <button
              type="button"
              onClick={() => void reloadRequests()}
            >
              Refresh
            </button>
          </div>
          {requestsLoading && <Skeleton />}

          {requestsError && <ErrorBanner error={requestsError} />}

          {!requestsLoading &&
            !requestsError &&
            borrowRequests.length === 0 && (
              <p>No pending borrowing requests.</p>
            )}

          {!requestsLoading && !requestsError && borrowRequests.length > 0 && (
            <div style={{ overflowX: "auto" }}>
              <table>
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Student ID</th>
                    <th>Book</th>
                    <th>Author</th>
                    <th>Available copies</th>
                    <th>Requested date</th>
                    <th>Status</th>
                  </tr>
                </thead>

                <tbody>
                  {borrowRequests.map((request) => (
                    <tr key={request.id}>
                      <td>{request.student_name || "—"}</td>
                      <td>{request.student_code || "—"}</td>
                      <td>{request.book_title || "—"}</td>
                      <td>{request.author || "—"}</td>
                      <td>{request.available_copies ?? "—"}</td>
                      <td>
                        {request.requested_at
                          ? new Date(request.requested_at).toLocaleDateString()
                          : "—"}
                      </td>
                      <td>{request.status}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {canViewLoans && (
        <section>
          <div className="row-between">
            <h3>
              {me.role === "parent" || me.role === "student"
                ? "My Library Loans"
                : "School Library Loans"}
            </h3>
            <span className="muted small">{loans.length} loans displayed</span>
          </div>

          <ErrorBanner
            error={loansError}
            onRetry={() => void reloadLoans()}
          />

          {loansLoading ? (
            <Skeleton className="line" />
          ) : loans.length === 0 ? (
            <div
              style={{
                width: "100%",
                boxSizing: "border-box",
                padding: "20px",
                background: "var(--surface-secondary, #f5f5f5)",
                borderRadius: "8px",
              }}
            >
              <p>No library loans found.</p>
            </div>
          ) : (
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Book</th>
                    <th>Student</th>
                    <th>Issued</th>
                    <th>Due date</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {loans.map((loan) => (
                    <tr key={loan.id}>
                      <td>{loan.book_title || "—"}</td>
                      <td>{loan.student_name || loan.student_code || "—"}</td>
                      <td>
                        {loan.issued_on ? loan.issued_on.slice(0, 10) : "—"}
                      </td>
                      <td>{loan.due_on ? loan.due_on.slice(0, 10) : "—"}</td>
                      <td>
                        {loan.returned_on
                          ? "Returned"
                          : loan.is_overdue
                            ? "Overdue"
                            : "Borrowed"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
