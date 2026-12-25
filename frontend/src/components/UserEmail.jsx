import { Chip } from './ui';
export default function UserEmail({ user }) {
  return (
    <>
      {user.email}
      {user.email_verified === false && <> <Chip label="未驗證" size="sm" color="warning" /></>}
    </>
  );
}