// Cuts the three recordings into one file for each person, so that a browser only ever downloads
// what the person looking at it may see.

/** The reviews of a state carry the reviewer's reason, which is not for the client (API_REQUESTS.md). */
function withoutReasons(person) {
  const states = Object.fromEntries(
    Object.entries(person.states).map(([event, state]) => [
      event,
      state.reviews
        ? { ...state, reviews: state.reviews.map((review) => Object.fromEntries(Object.entries(review).filter(([key]) => key !== "reason"))) }
        : state,
    ]),
  );
  return { ...person, states };
}

/** File names (without ".json") to their contents. */
export function split(story, window, investigation) {
  const { people, ...common } = story;
  const files = { story: common };
  for (const [actor, person] of Object.entries(people)) {
    const client = /client/i.test(story.actors.find((a) => a.actor_id === actor)?.role ?? "");
    files[`story.${actor}`] = client ? withoutReasons(person) : person;
  }
  for (const [name, recording] of Object.entries({ window, investigation })) {
    files[name] = { run: recording.run, actor: recording.actor };
    files[`${name}.${recording.actor}`] = recording;
  }
  return files;
}
