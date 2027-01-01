insert into storage.buckets (id, name, public, file_size_limit)
values ('semesterly-files', 'semesterly-files', false, 4194304)
on conflict (id) do nothing;
