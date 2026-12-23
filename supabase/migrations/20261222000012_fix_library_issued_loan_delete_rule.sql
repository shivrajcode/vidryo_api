
-- SQL Title: Prevent Deletion of Loans Referenced by Issued Library Requests

alter table public.library_borrow_requests
drop constraint library_borrow_requests_issued_loan_id_fkey;

alter table public.library_borrow_requests
add constraint library_borrow_requests_issued_loan_id_fkey
foreign key (issued_loan_id)
references public.library_loans (id)
on delete restrict;
