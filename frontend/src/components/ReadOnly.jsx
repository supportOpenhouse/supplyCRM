import { useAuth } from '../contexts/AuthContext.jsx';
import { toast } from '../utils/toast.js';

// Around a page's actions. For someone who may only look (`user.read_only`, the text from the server) every control inside is
// disabled and a click on it shows that text as a toast. Everyone else gets the children as they are.
export default function ReadOnly({ children }) {
  const { user } = useAuth();
  if (!user.read_only) return children;
  return <fieldset disabled className="read-only" onClick={() => toast(user.read_only)}>{children}</fieldset>;
}
