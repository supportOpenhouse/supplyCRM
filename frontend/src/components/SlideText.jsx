const PX_PER_SEC = 70;

const lines = (el) => (el.matches('.slide-text') ? [el] : el.querySelectorAll('.slide-text'));
const start = ({ currentTarget }) => lines(currentTarget).forEach((el) => {
  const over = el.scrollWidth - el.clientWidth;
  if (over < 2) return;
  el.style.setProperty('--slide-x', `${-over}px`);
  el.style.setProperty('--slide-t', `${Math.max(0.35, over / PX_PER_SEC)}s`);
  el.classList.add('sliding');
});
const stop = ({ currentTarget }) => lines(currentTarget).forEach((el) => el.classList.remove('sliding'));

// Spread on a button or card so hovering anywhere on it slides the text inside.
export const slideOnHover = { onMouseEnter: start, onMouseLeave: stop, onFocus: start, onBlur: stop };

/**
 * One strict line: text past the edge shows "…", and slides to its end while the
 * pointer (or keyboard focus) is on it. Text that fits never moves.
 * `passive`: a parent carrying slideOnHover does the triggering.
 */
export default function SlideText({ children, className = '', passive = false }) {
  return (
    <span className={`slide-text ${className}`} {...(passive ? {} : slideOnHover)}>
      <span className="slide-text-in">{children}</span>
    </span>
  );
}
