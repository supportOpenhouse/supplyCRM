import { lookOnly, useAuth } from '../contexts/AuthContext.jsx';
import { toast } from '../utils/toast.js';

// Around a page's actions. `page` = the access key of the page the action's API belongs to. For someone who may only look there
// (lookOnly) every control inside is disabled and a click on it shows why as a toast. Everyone else gets the children as they are.
export default function ReadOnly({ page, children }) {
  const { user } = useAuth();
  const why = lookOnly(user, page);
  if (!why) return children;
  return <fieldset disabled className="read-only" onClick={() => toast(why)}>{children}</fieldset>;
}
